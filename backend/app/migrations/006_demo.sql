-- Migration 006: which day the demo was built for.
--
-- In demo mode (LINESATHI_DEMO=1, the public link) the app opens on a ready-made
-- working day: two weeks of counted days, today with two hours counted, an order.
-- The demo is built again the first time it's opened on a new day, so a visitor
-- never lands on last week's "today". One row per line; none outside demo mode.

CREATE TABLE demo (
    line_id  TEXT PRIMARY KEY,
    day      TEXT NOT NULL,   -- YYYY-MM-DD: the "today" the demo was built for
    built_at TEXT NOT NULL
);
