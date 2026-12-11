-- Migration 005: who the supervisor kept in place.
--
-- The optimizer suggests moves; the supervisor can refuse any of them ("keep
-- Rahima where she is"), and the plan is remade around that person. The day
-- records who was kept, so later plans that day (the hourly suggestion) keep
-- them too, and the safeguards screen can show that the supervisor decided.
--
-- A JSON list of worker ids, like `absent`. Existing days kept nobody.

ALTER TABLE days ADD COLUMN kept TEXT NOT NULL DEFAULT '[]';
