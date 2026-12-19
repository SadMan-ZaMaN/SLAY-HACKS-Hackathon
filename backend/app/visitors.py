"""On the public demo, every browser gets its own copy of the demo.

One shared demo breaks as soon as two people visit: each sees what the other saved, a reset resets both, and
someone in another time zone (where it's still yesterday) rebuilds it for their date and wipes the other's.

So the app sends two headers with every request: X-Demo-Visitor, a random id the browser made up, and
X-Demo-Day, the visitor's date. In demo mode the id picks a small database of its own, in a folder beside
the main one, filled with the ready-made demo the first time it's seen. The date is there because a free
server forgets its files when it sleeps: a page left open still finds a demo when it wakes.

The id says nothing about the person. Only the MAX_VISITORS most recently used copies are kept.
"""

from __future__ import annotations

import os
import re
import threading
import uuid
from contextlib import suppress
from datetime import date
from pathlib import Path

from app.demo import fill_demo
from app.storage import Store, database_path

MAX_VISITORS = 200  # about 0.25 MB each
VISITOR_ID = re.compile(r"[0-9a-f]{32}")  # also what makes it safe to use in a file name

_creating = threading.Lock()


def folder() -> Path:
    return database_path().with_name("demo-visitors")


def visitor_store(visitor: str, day: date) -> Store:
    """The visitor's own database. The first time, it's made with the demo built for `day`."""
    if not VISITOR_ID.fullmatch(visitor):
        raise ValueError("not a visitor id")
    path = folder() / f"{visitor}.db"
    if not path.is_file():
        with _creating:
            if not path.is_file():  # another request of the same page may have just made it
                # Filled under another name, then renamed: nobody ever finds it half made.
                unfinished = path.with_name(f"{uuid.uuid4().hex}.part")
                fill_demo(Store(unfinished), day)
                unfinished.replace(path)
                forget_the_oldest()
    with suppress(OSError):
        os.utime(path)  # used just now
    return Store(path)


def forget_the_oldest() -> None:
    """Deletes the copies used longest ago, beyond MAX_VISITORS."""
    copies = sorted(folder().glob("*.db"), key=lambda f: f.stat().st_mtime, reverse=True)
    for old in copies[MAX_VISITORS:]:
        with suppress(OSError):  # on Windows, one that's open right now can't be deleted: next time
            old.unlink()
