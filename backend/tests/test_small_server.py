"""Running on a small free server: the thread setting, the solver's clock, and the plan cache."""

import json

import pytest

import app.optimizer as optimizer
from app import plan_cache
from app.data_loader import load_line, load_style
from app.digit_model import DigitModel
from app.machine import cpus, solver_time_factor
from app.optimizer import BalanceSettings, balance_line

ABSENT = {"W01", "W28", "W39"}


@pytest.fixture
def style_and_line():
    return load_style(), load_line()


# --- machine.py ---------------------------------------------------------------------------------------------


def test_nothing_changes_unless_the_settings_are_given(monkeypatch):
    monkeypatch.delenv("LINESATHI_CPUS", raising=False)
    monkeypatch.delenv("LINESATHI_SOLVER_TIME_FACTOR", raising=False)
    assert cpus() is None
    assert solver_time_factor() == 1.0


@pytest.mark.parametrize("value", ["0", "-2"])
def test_cpus_must_be_at_least_one(monkeypatch, value):
    monkeypatch.setenv("LINESATHI_CPUS", value)
    with pytest.raises(ValueError):
        cpus()


def test_the_digit_model_uses_one_thread_on_a_small_server(monkeypatch):
    monkeypatch.setenv("LINESATHI_CPUS", "1")
    options = DigitModel().session.get_session_options()
    assert options.intra_op_num_threads == 1
    assert options.inter_op_num_threads == 1


def test_the_solver_uses_one_worker_and_a_longer_clock_on_a_small_server(monkeypatch, style_and_line):
    """Catches the parameters the solver was given, by wrapping CpSolver.solve."""
    monkeypatch.setenv("LINESATHI_CPUS", "1")
    monkeypatch.setenv("LINESATHI_SOLVER_TIME_FACTOR", "5")
    seen = []
    real_solve = optimizer.cp_model.CpSolver.solve

    def spy(solver, model, *args, **kwargs):
        seen.append((solver.parameters.num_workers, solver.parameters.max_time_in_seconds))
        return real_solve(solver, model, *args, **kwargs)

    monkeypatch.setattr(optimizer.cp_model.CpSolver, "solve", spy)
    style, line = style_and_line
    balance_line(style, line, ABSENT, settings=BalanceSettings(time_limit_seconds=2.0))
    assert seen and all(workers == 1 and clock == 10.0 for workers, clock in seen)


# --- plan_cache.py ------------------------------------------------------------------------------------------


@pytest.fixture
def cache_file(tmp_path, monkeypatch):
    """Record into a temporary file, then read from it, instead of app/data/plan_cache.json."""
    path = tmp_path / "plans.json"
    monkeypatch.setattr(plan_cache, "CACHE_FILE", path)
    plan_cache.saved_answers.cache_clear()
    yield path
    plan_cache.saved_answers.cache_clear()


def solves(monkeypatch) -> list[int]:
    """Counts the times the solver really runs."""
    calls = []
    real = optimizer.solve_line

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(optimizer, "solve_line", counting)
    return calls


def test_a_recorded_answer_is_given_back_without_solving(monkeypatch, cache_file, style_and_line):
    style, line = style_and_line
    monkeypatch.setenv("LINESATHI_PLAN_CACHE_RECORD", str(cache_file))
    first = balance_line(style, line, ABSENT)
    monkeypatch.delenv("LINESATHI_PLAN_CACHE_RECORD")

    plan_cache.saved_answers.cache_clear()
    monkeypatch.setenv("LINESATHI_PLAN_CACHE", "1")
    calls = solves(monkeypatch)
    again = balance_line(style, line, ABSENT)
    assert calls == []
    assert again == first


def test_a_different_question_is_solved(monkeypatch, cache_file, style_and_line):
    style, line = style_and_line
    monkeypatch.setenv("LINESATHI_PLAN_CACHE_RECORD", str(cache_file))
    balance_line(style, line, ABSENT)
    monkeypatch.delenv("LINESATHI_PLAN_CACHE_RECORD")

    plan_cache.saved_answers.cache_clear()
    monkeypatch.setenv("LINESATHI_PLAN_CACHE", "1")
    calls = solves(monkeypatch)
    balance_line(style, line, ABSENT | {"W02"})  # one more person absent
    balance_line(style, line, ABSENT, settings=BalanceSettings(max_moves=3))  # a different setting
    assert len(calls) == 2


def test_the_cache_is_off_unless_switched_on(monkeypatch, tmp_path, style_and_line):
    style, line = style_and_line
    monkeypatch.delenv("LINESATHI_PLAN_CACHE", raising=False)
    key = plan_cache.question_key(style, line, ABSENT, None, BalanceSettings())
    path = tmp_path / "plans.json"
    path.write_text(json.dumps({key: {"not": "used"}}), encoding="utf-8")
    monkeypatch.setattr(plan_cache, "CACHE_FILE", path)
    plan_cache.saved_answers.cache_clear()
    assert plan_cache.lookup(key) is None
    monkeypatch.setenv("LINESATHI_PLAN_CACHE", "1")
    assert plan_cache.lookup(key) == {"not": "used"}
    plan_cache.saved_answers.cache_clear()


def test_the_key_changes_with_every_part_of_the_question(style_and_line):
    style, line = style_and_line
    base = plan_cache.question_key(style, line, ABSENT, None, BalanceSettings())
    faster = line.model_copy(update={"workers": [line.workers[0].model_copy(update={"skills": {k: v * 1.1 for k, v in line.workers[0].skills.items()}})] + line.workers[1:]})
    others = [
        plan_cache.question_key(style, faster, ABSENT, None, BalanceSettings()),  # a learned speed changed
        plan_cache.question_key(style, line, ABSENT - {"W01"}, None, BalanceSettings()),
        plan_cache.question_key(style, line, ABSENT, line.standard_plan.model_copy(update={"allocations": {}}), BalanceSettings()),
        plan_cache.question_key(style, line, ABSENT, None, BalanceSettings(repeatable=True)),
    ]
    assert len({base, *others}) == 5
    assert plan_cache.question_key(style, line, set(sorted(ABSENT, reverse=True)), None, BalanceSettings()) == base


def test_the_key_is_the_same_with_windows_or_linux_line_endings(tmp_path, monkeypatch, style_and_line):
    """Render checks the code out with \\n, Windows with \\r\\n: the same code must give the same key."""
    style, line = style_and_line
    unix, windows = tmp_path / "unix.py", tmp_path / "windows.py"
    unix.write_bytes(b"a = 1\nb = 2\n")
    windows.write_bytes(b"a = 1\r\nb = 2\r\n")
    keys = []
    for f in (unix, windows):
        monkeypatch.setattr(plan_cache, "CODE_FILES", [f])
        plan_cache.code_fingerprint.cache_clear()
        keys.append(plan_cache.question_key(style, line, ABSENT, None, BalanceSettings()))
    plan_cache.code_fingerprint.cache_clear()
    assert keys[0] == keys[1]


def test_the_shipped_cache_matches_the_code(monkeypatch):
    """Every answer in app/data/plan_cache.json was made by the solver code as it is now: change
    optimizer.py, line_math.py or domain.py and this fails until `npm run plans:cache` is run again."""
    from app.plan_cache import CACHE_FILE

    if not CACHE_FILE.is_file():
        pytest.skip("No plan cache made yet")
    meta = json.loads(CACHE_FILE.with_suffix(".meta.json").read_text(encoding="utf-8"))
    plan_cache.code_fingerprint.cache_clear()
    assert meta["code"] == plan_cache.code_fingerprint().hex()
