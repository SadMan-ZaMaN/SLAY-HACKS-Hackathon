"""Saves each working day (who was absent, the plan, the pieces counted each hour) and the order.

The database is SQLite: a whole database in one file (backend/linesathi.db),
built into Python, with no server to run or pay for. Plans and their metrics are
stored as JSON text, because the app always reads them whole. Counts get a table
of their own, because the hourly analysis and skill learning look them up one
step at a time.

Tables (the exact columns are in migrations/*.sql):
    days    one row per line per date: who was absent, who was kept in place, when the day started, the overtime worked
    plans   the plan in force from a given hour; the morning plan starts at hour 0
    hours   one row per confirmed hour: where the numbers came from, and when
    counts  pieces each step made in that hour, and what the sheet reader read
    orders  the order the line is sewing: quantity, ship date, the day it started
    demo    in demo mode, the day the ready-made demo was built for
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.domain import LinePlan
from app.line_math import PlanMetrics
from app.sheet_layout import MAX_HOURS, hour_labels

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "linesathi.db"
DEMO_PATH = DEFAULT_PATH.with_name("demo.db")  # demo mode's own database, so a reset never touches linesathi.db

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def load_migrations(folder: Path = MIGRATIONS_DIR) -> list[str]:
    """The .sql files in migrations/, in order: 001_*.sql upgrades a database
    from version 0 to 1, 002_*.sql from 1 to 2, and so on."""
    files = sorted(folder.glob("*.sql"))
    numbers = [int(match[1]) if (match := re.fullmatch(r"(\d{3})_\w+\.sql", f.name)) else None for f in files]
    if numbers != list(range(1, len(files) + 1)):
        names = ", ".join(f.name for f in files)
        raise RuntimeError(f"Migrations must be named 001_name.sql, 002_name.sql, ... with no gaps or repeats. Found: {names}")
    return [f.read_text(encoding="utf-8") for f in files]


MIGRATIONS = load_migrations()

Source = Literal["photo", "typed"]


class StepCount(BaseModel):
    operation_id: int
    pieces: int = Field(ge=0, le=999, description="Pieces the step finished in the hour, as the supervisor confirmed it.")
    read_as: int | None = Field(
        default=None,
        ge=0,
        le=999,
        description="What the sheet reader read, when the number came from a photo. Kept to measure the reader on real sheets.",
    )


class HourRecord(BaseModel):
    hour: int = Field(description="0 = the first working hour.")
    label: str = Field(description='The hour as printed on the sheet, e.g. "8–9".')
    source: Source
    unusual: bool = Field(description="Marked by the supervisor (power cut, breakdown...): skill learning skips it.")
    confirmed_at: datetime
    counts: list[StepCount]


class PlanRecord(BaseModel):
    from_hour: int = Field(description="The plan is in force from this hour until the next plan's from_hour.")
    reason: Literal["morning", "change"]
    plan: LinePlan
    metrics: PlanMetrics = Field(description="What the plan promised when it was made. Kept as it was, even after skills are relearned.")
    created_at: datetime


class DayRecord(BaseModel):
    day: date
    line_id: str
    absent: list[str]
    kept: list[str] = Field(default_factory=list, description="Workers the supervisor kept in place: no plan that day moves them.")
    max_moves: int | None = Field(description="The move limit the morning plan was made with (None = no limit).")
    started_at: datetime
    plans: list[PlanRecord]
    hours: list[HourRecord]
    overtime_hours: int = Field(default=0, description="Overtime the line worked after the 8 regular hours, as the supervisor saved it.")
    overtime_finished: int = Field(default=0, description="Shirts finished in the overtime: the hourly sheet only has the regular hours.")


class OrderRecord(BaseModel):
    id: int
    line_id: str
    reference: str = Field(description='How the factory names the order, e.g. "PO 4471, navy polo".')
    quantity: int = Field(description="Shirts ordered.")
    ship_date: date = Field(description="The day the goods leave the factory.")
    started_on: date = Field(description="The first day whose finished shirts count toward this order.")
    made_before: int = Field(description="Shirts finished before started_on, e.g. before the app was used.")
    created_at: datetime


class DayNotStarted(Exception):
    """Hourly numbers arrived for a day whose morning plan was never saved."""


class DayLocked(Exception):
    """The morning plan can't be replaced: hourly numbers were already counted against it."""


class Store:
    """All reading and writing of saved days goes through here."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            _migrate(db)

    def get_day(self, line_id: str, day: date) -> DayRecord | None:
        with self._reading() as db:
            return _load_day(db, line_id, day)

    def start_day(
        self,
        line_id: str,
        day: date,
        absent: list[str],
        max_moves: int | None,
        plan: LinePlan,
        metrics: PlanMetrics,
        kept: list[str] | None = None,
        at: datetime | None = None,
    ) -> DayRecord:
        """Saves the morning plan. Starting again replaces it, until the first hour is saved.
        `at` is when it was saved (now if None): the demo gives its days a morning's times."""
        now = _stamp(at)
        kept_json = json.dumps(kept or [])
        with self._transaction() as db:
            row = db.execute("SELECT id FROM days WHERE line_id = ? AND day = ?", (line_id, day.isoformat())).fetchone()
            if row is None:
                day_id = db.execute(
                    "INSERT INTO days (line_id, day, absent, kept, max_moves, started_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (line_id, day.isoformat(), json.dumps(absent), kept_json, max_moves, now),
                ).lastrowid
            else:
                day_id = row["id"]
                if db.execute("SELECT 1 FROM hours WHERE day_id = ?", (day_id,)).fetchone():
                    raise DayLocked("Hourly numbers are already saved for this day, so its morning plan can't be replaced.")
                db.execute("UPDATE days SET absent = ?, kept = ?, max_moves = ? WHERE id = ?", (json.dumps(absent), kept_json, max_moves, day_id))
                db.execute("DELETE FROM plans WHERE day_id = ?", (day_id,))
            db.execute(
                "INSERT INTO plans (day_id, from_hour, reason, plan, metrics, created_at) VALUES (?, 0, 'morning', ?, ?, ?)",
                (day_id, plan.model_dump_json(), metrics.model_dump_json(), now),
            )
            return _require_day(db, line_id, day)

    def change_plan(
        self, line_id: str, day: date, from_hour: int, plan: LinePlan, metrics: PlanMetrics, at: datetime | None = None
    ) -> DayRecord:
        """Puts a new plan in force from an hour that hasn't been counted yet, replacing any plan from that hour on."""
        if not 1 <= from_hour < MAX_HOURS:
            raise ValueError(f"a change starts at hour 1 to {MAX_HOURS - 1}, not {from_hour}; hour 0 is the morning plan")
        with self._transaction() as db:
            row = db.execute("SELECT id FROM days WHERE line_id = ? AND day = ?", (line_id, day.isoformat())).fetchone()
            if row is None:
                raise DayNotStarted("This day hasn't been started. Save the morning plan first.")
            day_id = row["id"]
            last_counted = db.execute("SELECT MAX(hour) FROM hours WHERE day_id = ?", (day_id,)).fetchone()[0]
            if last_counted is not None and from_hour <= last_counted:
                raise DayLocked("That hour is already counted. A change can start from the next hour not yet counted.")
            # Plans from this hour on were made before what we know now: the new one replaces them.
            db.execute("DELETE FROM plans WHERE day_id = ? AND from_hour >= ?", (day_id, from_hour))
            db.execute(
                "INSERT INTO plans (day_id, from_hour, reason, plan, metrics, created_at) VALUES (?, ?, 'change', ?, ?, ?)",
                (day_id, from_hour, plan.model_dump_json(), metrics.model_dump_json(), _stamp(at)),
            )
            return _require_day(db, line_id, day)

    def save_hour(
        self,
        line_id: str,
        day: date,
        hour: int,
        source: Source,
        counts: list[StepCount],
        unusual: bool = False,
        at: datetime | None = None,
    ) -> DayRecord:
        """Saves one hour's confirmed numbers, replacing any saved before for that hour."""
        if not 0 <= hour < MAX_HOURS:
            raise ValueError(f"hour must be 0 to {MAX_HOURS - 1}, not {hour}")
        with self._transaction() as db:
            row = db.execute("SELECT id FROM days WHERE line_id = ? AND day = ?", (line_id, day.isoformat())).fetchone()
            if row is None:
                raise DayNotStarted("This day hasn't been started. Save the morning plan first.")
            day_id = row["id"]
            # Deleting the hour deletes its counts too (ON DELETE CASCADE).
            db.execute("DELETE FROM hours WHERE day_id = ? AND hour = ?", (day_id, hour))
            db.execute(
                "INSERT INTO hours (day_id, hour, source, unusual, confirmed_at) VALUES (?, ?, ?, ?, ?)",
                (day_id, hour, source, int(unusual), _stamp(at)),
            )
            db.executemany(
                "INSERT INTO counts (day_id, hour, operation_id, pieces, read_as) VALUES (?, ?, ?, ?, ?)",
                [(day_id, hour, c.operation_id, c.pieces, c.read_as) for c in counts],
            )
            return _require_day(db, line_id, day)

    def save_overtime(self, line_id: str, day: date, hours: int, finished: int) -> DayRecord:
        """Saves the overtime the line worked on a started day, replacing what was saved before."""
        with self._transaction() as db:
            updated = db.execute(
                "UPDATE days SET overtime_hours = ?, overtime_finished = ? WHERE line_id = ? AND day = ?",
                (hours, finished, line_id, day.isoformat()),
            ).rowcount
            if not updated:
                raise DayNotStarted("This day hasn't been started. Save the morning plan first.")
            return _require_day(db, line_id, day)

    def all_days(self, line_id: str) -> list[DayRecord]:
        """Every saved day of a line, oldest first: the history skill learning learns from."""
        with self._reading() as db:
            dates = [row["day"] for row in db.execute("SELECT day FROM days WHERE line_id = ? ORDER BY day", (line_id,))]
            return [_require_day(db, line_id, date.fromisoformat(d)) for d in dates]

    def set_order(
        self, line_id: str, reference: str, quantity: int, ship_date: date, started_on: date, made_before: int = 0
    ) -> OrderRecord:
        """Makes this the line's current order. The previous one stays in the table as history."""
        with self._transaction() as db:
            order_id = db.execute(
                "INSERT INTO orders (line_id, reference, quantity, ship_date, started_on, made_before, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (line_id, reference, quantity, ship_date.isoformat(), started_on.isoformat(), made_before, _now()),
            ).lastrowid
            return OrderRecord.model_validate(dict(db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()))

    def current_order(self, line_id: str) -> OrderRecord | None:
        """The line's latest order, or None if it has none."""
        with self._connect() as db:
            row = db.execute("SELECT * FROM orders WHERE line_id = ? ORDER BY id DESC LIMIT 1", (line_id,)).fetchone()
            return OrderRecord.model_validate(dict(row)) if row else None

    def clear_line(self, line_id: str) -> None:
        """Forgets everything saved for a line: its days, its orders and its demo mark. Only the demo uses it."""
        with self._transaction() as db:
            db.execute("DELETE FROM days WHERE line_id = ?", (line_id,))  # plans, hours and counts go with them
            db.execute("DELETE FROM orders WHERE line_id = ?", (line_id,))
            db.execute("DELETE FROM demo WHERE line_id = ?", (line_id,))

    def contents(self) -> bytes:
        """The whole database, as it would be in its file."""
        with self._connect() as db:
            return db.serialize()

    def replace_with(self, contents: bytes) -> None:
        """Swaps everything saved here for another database's contents, in one step: a page
        loading meanwhile sees all of the old or all of the new. Only the demo uses it."""
        source = sqlite3.connect(":memory:")
        try:
            source.deserialize(contents)
            with self._connect() as db:
                source.backup(db)
        finally:
            source.close()

    def demo_day(self, line_id: str) -> date | None:
        """The day the demo was last built for, or None if it never was."""
        with self._connect() as db:
            row = db.execute("SELECT day FROM demo WHERE line_id = ?", (line_id,)).fetchone()
            return date.fromisoformat(row["day"]) if row else None

    def mark_demo(self, line_id: str, day: date) -> None:
        with self._transaction() as db:
            db.execute(
                "INSERT INTO demo (line_id, day, built_at) VALUES (?, ?, ?)"
                " ON CONFLICT (line_id) DO UPDATE SET day = excluded.day, built_at = excluded.built_at",
                (line_id, day.isoformat(), _now()),
            )

    def delete_day(self, line_id: str, day: date) -> bool:
        """Removes a day and everything saved for it. Returns False if there was nothing to remove."""
        with self._transaction() as db:
            return db.execute("DELETE FROM days WHERE line_id = ? AND day = ?", (line_id, day.isoformat())).rowcount > 0

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # isolation_level=None: we begin and end transactions ourselves (see _transaction).
        db = sqlite3.connect(self.path, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")  # off by default in SQLite, and set per connection
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _reading(self) -> Iterator[sqlite3.Connection]:
        """Several reads that all see the same moment. Without it, a day can be in the list
        and then gone by the next read, because someone deleted it in between."""
        with self._connect() as db:
            db.execute("BEGIN")
            yield db
            db.execute("COMMIT")

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """All of the writes inside happen, or none of them do.

        BEGIN IMMEDIATE takes the write lock at the start, so if two phones save at
        the same moment, the second waits for the first instead of mixing with it.
        """
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")


def demo_mode() -> bool:
    """LINESATHI_DEMO=1: the public demo, which opens on a ready-made day and can be reset (app/demo.py)."""
    return os.environ.get("LINESATHI_DEMO") == "1"


def database_path() -> Path:
    """The file named in LINESATHI_DB, else backend/demo.db in demo mode, else backend/linesathi.db."""
    return Path(os.environ.get("LINESATHI_DB") or (DEMO_PATH if demo_mode() else DEFAULT_PATH))


@lru_cache
def default_store() -> Store:
    """The app's database (see database_path)."""
    return Store(database_path())


# One migration at a time. The first page sends its requests together, and each thread that opens
# the store would otherwise read "version 0" before any of them had migrated, then create the same
# tables twice. The version is read inside the lock, so a thread that waited finds the work done.
# (This covers the one server process the app runs as; a second process would need the lock in SQLite.)
_MIGRATING = threading.Lock()


def _migrate(db: sqlite3.Connection) -> None:
    with _MIGRATING:
        _migrate_now(db)


def _migrate_now(db: sqlite3.Connection) -> None:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise RuntimeError(f"The database is version {version}, newer than this code ({len(MIGRATIONS)}). Update the app.")
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        db.executescript(f"BEGIN IMMEDIATE; {script} PRAGMA user_version = {number}; COMMIT;")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _stamp(at: datetime | None) -> str:
    """A saved time in UTC, like _now(): `at` if given (it must carry its time zone), else now."""
    if at is None:
        return _now()
    if at.tzinfo is None:
        raise ValueError("a saved time needs its time zone")
    return at.astimezone(timezone.utc).isoformat(timespec="seconds")


def _require_day(db: sqlite3.Connection, line_id: str, day: date) -> DayRecord:
    record = _load_day(db, line_id, day)
    assert record is not None, "the day was written in this same transaction"
    return record


def _load_day(db: sqlite3.Connection, line_id: str, day: date) -> DayRecord | None:
    row = db.execute("SELECT * FROM days WHERE line_id = ? AND day = ?", (line_id, day.isoformat())).fetchone()
    if row is None:
        return None
    day_id = row["id"]

    plans = [
        PlanRecord(
            from_hour=p["from_hour"],
            reason=p["reason"],
            plan=LinePlan.model_validate_json(p["plan"]),
            metrics=PlanMetrics.model_validate_json(p["metrics"]),
            created_at=p["created_at"],
        )
        for p in db.execute("SELECT * FROM plans WHERE day_id = ? ORDER BY from_hour", (day_id,))
    ]

    counts: dict[int, list[StepCount]] = {}
    for c in db.execute("SELECT * FROM counts WHERE day_id = ? ORDER BY hour, operation_id", (day_id,)):
        counts.setdefault(c["hour"], []).append(StepCount(operation_id=c["operation_id"], pieces=c["pieces"], read_as=c["read_as"]))

    labels = hour_labels(MAX_HOURS)
    hours = [
        HourRecord(
            hour=h["hour"],
            label=labels[h["hour"]],
            source=h["source"],
            unusual=bool(h["unusual"]),
            confirmed_at=h["confirmed_at"],
            counts=counts.get(h["hour"], []),
        )
        for h in db.execute("SELECT * FROM hours WHERE day_id = ? ORDER BY hour", (day_id,))
    ]

    return DayRecord(
        day=row["day"],
        line_id=row["line_id"],
        absent=json.loads(row["absent"]),
        kept=json.loads(row["kept"]),
        max_moves=row["max_moves"],
        started_at=row["started_at"],
        plans=plans,
        hours=hours,
        overtime_hours=row["overtime_hours"],
        overtime_finished=row["overtime_finished"],
    )
