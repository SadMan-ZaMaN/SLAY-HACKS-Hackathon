-- Migration 001: saved working days, their plans and hourly counts.
--
-- storage.py runs every file in this folder once, in number order, each inside
-- a transaction, and records the last number in the database (PRAGMA user_version).
--
-- Rules:
--   * Never edit a file once it has run on any database: add 002_..., 003_... instead.
--   * No BEGIN or COMMIT in here: storage.py adds them.
--   * SQLite has four column types: INTEGER, REAL, TEXT, BLOB.
--     Dates and times are stored as ISO text, JSON as text.

CREATE TABLE days (
    id         INTEGER PRIMARY KEY,   -- auto-increments, like SERIAL in Postgres
    line_id    TEXT NOT NULL,
    day        TEXT NOT NULL,         -- YYYY-MM-DD in the factory's time zone
    absent     TEXT NOT NULL,         -- JSON list of worker ids
    max_moves  INTEGER,               -- the move limit the plan was made with; NULL = no limit
    started_at TEXT NOT NULL,         -- ISO time in UTC
    UNIQUE (line_id, day)
);

-- The plan in force from from_hour until the next plan's from_hour.
CREATE TABLE plans (
    day_id     INTEGER NOT NULL REFERENCES days (id) ON DELETE CASCADE,
    from_hour  INTEGER NOT NULL,      -- 0 = the first working hour
    reason     TEXT NOT NULL CHECK (reason IN ('morning', 'change')),
    plan       TEXT NOT NULL,         -- JSON LinePlan
    metrics    TEXT NOT NULL,         -- JSON PlanMetrics: what the plan promised when it was made
    created_at TEXT NOT NULL,
    PRIMARY KEY (day_id, from_hour)
);

-- One row per hour the supervisor has confirmed.
CREATE TABLE hours (
    day_id       INTEGER NOT NULL REFERENCES days (id) ON DELETE CASCADE,
    hour         INTEGER NOT NULL,    -- 0 = the first working hour (8-9)
    source       TEXT NOT NULL CHECK (source IN ('photo', 'typed')),
    confirmed_at TEXT NOT NULL,
    PRIMARY KEY (day_id, hour)
);

-- Pieces each step made in a confirmed hour.
CREATE TABLE counts (
    day_id       INTEGER NOT NULL,
    hour         INTEGER NOT NULL,
    operation_id INTEGER NOT NULL,
    pieces       INTEGER NOT NULL CHECK (pieces BETWEEN 0 AND 999),
    read_as      INTEGER,             -- what the sheet reader read; NULL when typed in
    PRIMARY KEY (day_id, hour, operation_id),
    FOREIGN KEY (day_id, hour) REFERENCES hours (day_id, hour) ON DELETE CASCADE
);
