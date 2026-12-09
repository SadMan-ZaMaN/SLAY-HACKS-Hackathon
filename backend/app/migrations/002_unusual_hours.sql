-- Migration 002: let the supervisor mark an hour as unusual.
--
-- A power cut or a machine breakdown makes everyone look slow. Skill learning
-- (skill_learning.py) skips hours marked unusual, so one bad hour can't teach
-- the app that the whole line got slower. The counts are still saved and still
-- shown; only the learning ignores them.
--
-- Existing hours get the default, 0: they count as normal hours.

ALTER TABLE hours ADD COLUMN unusual INTEGER NOT NULL DEFAULT 0 CHECK (unusual IN (0, 1));
