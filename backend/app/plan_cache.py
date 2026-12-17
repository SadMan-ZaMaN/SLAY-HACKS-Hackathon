"""Answers the solver has already given, saved to a file, for a server too small to solve quickly.

On Render's free instance (0.1 CPU) one re-plan takes over a minute; on a laptop it takes about 2 seconds.
So scripts/make_plan_cache.py asks the public demo's questions on a laptop, at full power, and saves every
answer to data/plan_cache.json. With LINESATHI_PLAN_CACHE=1 (the Dockerfile sets it), balance_line looks
the question up there first, and solves only a question it hasn't seen.

The key is a fingerprint (SHA-256) of the whole question: the style, the line with its learned speeds, who
is absent, the base plan and every setting, plus the solver's own code. Change any of them and the key
changes, so a saved answer is only ever used for exactly the question it answers. See
chronicle/05-concepts/details/10-deployment-concepts.md.
"""

from __future__ import annotations

import json
import os
import threading
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel

CACHE_FILE = Path(__file__).parent / "data" / "plan_cache.json"
# The code that makes an answer. Its line endings are made the same first: Windows checks files out with
# \r\n, Linux (and so Render) with \n, and the same code must give the same key on both.
CODE_FILES = [Path(__file__).parent / name for name in ("optimizer.py", "line_math.py", "domain.py")]

_writing = threading.Lock()


def enabled() -> bool:
    return os.environ.get("LINESATHI_PLAN_CACHE") == "1"


def recording_to() -> Path | None:
    """LINESATHI_PLAN_CACHE_RECORD names the file to save new answers to (only make_plan_cache.py sets it)."""
    value = os.environ.get("LINESATHI_PLAN_CACHE_RECORD")
    return Path(value) if value else None


@lru_cache(maxsize=1)
def code_fingerprint() -> bytes:
    return b"".join(sha256(f.read_bytes().replace(b"\r\n", b"\n")).digest() for f in CODE_FILES)


def question_key(style: BaseModel, line: BaseModel, absent: set[str], base_plan: BaseModel | None, settings: BaseModel) -> str:
    question = {
        "style": style.model_dump(mode="json"),
        "line": line.model_dump(mode="json"),
        "absent": sorted(absent),
        "base_plan": base_plan.model_dump(mode="json") if base_plan is not None else None,
        "settings": settings.model_dump(mode="json"),
    }
    text = json.dumps(question, sort_keys=True, separators=(",", ":"))
    return sha256(code_fingerprint() + text.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def saved_answers() -> dict[str, dict]:
    """The cache file, read once. CACHE_FILE is looked up here, not fixed at import, so tests can point it elsewhere."""
    if not CACHE_FILE.is_file():
        return {}
    return json.loads(CACHE_FILE.read_text(encoding="utf-8"))


def lookup(key: str) -> dict | None:
    """The saved answer to this question, if the cache is on and has one."""
    if not enabled():
        return None
    return saved_answers().get(key)


def record(key: str, answer: BaseModel) -> None:
    """While make_plan_cache.py runs: save a new answer."""
    path = recording_to()
    if path is None:
        return
    with _writing:
        answers = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        answers[key] = answer.model_dump(mode="json")
        path.write_text(json.dumps(answers, sort_keys=True, separators=(",", ":")), encoding="utf-8")
