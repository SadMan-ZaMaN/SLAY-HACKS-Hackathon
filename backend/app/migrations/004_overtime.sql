-- Migration 004: the overtime the line worked each day.
--
-- The Labour Act allows 2 hours of overtime a day and, over a year, 8 a week on
-- average. The forecast never plans more than 2 a day; the yearly limit needs a
-- record of what was really worked (safeguards.py adds it up).
--
-- The hourly sheet has only the 8 regular hours, so the shirts finished in
-- overtime are saved here too: the order's count (forecast.py) needs them.
--
-- More than 2 hours can be saved. A record says what happened, and refusing an
-- illegal day would hide it; the app shows it as over the limit instead. Up to 6:
-- more than a 14-hour day is a typing mistake.
--
-- Existing days get 0 hours and 0 shirts.

ALTER TABLE days ADD COLUMN overtime_hours INTEGER NOT NULL DEFAULT 0 CHECK (overtime_hours BETWEEN 0 AND 6);
ALTER TABLE days ADD COLUMN overtime_finished INTEGER NOT NULL DEFAULT 0 CHECK (overtime_finished >= 0);
