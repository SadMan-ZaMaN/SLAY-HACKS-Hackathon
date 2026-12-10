-- Migration 003: the order the line is sewing.
--
-- The forecast (forecast.py) needs three facts about an order: how many shirts,
-- when they ship, and which days' production counts toward it. Pieces made so
-- far aren't stored: they are added up from the saved hours, like learned
-- speeds, plus `made_before` for anything finished before the app was used.
--
-- A new order is a new row; the line's current order is its latest row. Old
-- rows stay as a record of what was planned.

CREATE TABLE orders (
    id          INTEGER PRIMARY KEY,
    line_id     TEXT NOT NULL,
    reference   TEXT NOT NULL,         -- how the factory names it, e.g. "PO 4471, navy polo"
    quantity    INTEGER NOT NULL CHECK (quantity > 0),
    ship_date   TEXT NOT NULL,         -- YYYY-MM-DD: the day the goods leave the factory
    started_on  TEXT NOT NULL,         -- the first day whose finished shirts count toward this order
    made_before INTEGER NOT NULL DEFAULT 0 CHECK (made_before >= 0),  -- finished before started_on
    created_at  TEXT NOT NULL,
    CHECK (started_on < ship_date)     -- ISO dates compare correctly as text
);

CREATE INDEX orders_by_line ON orders (line_id, id);
