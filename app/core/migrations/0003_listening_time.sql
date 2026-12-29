-- Seconds of wall-clock listening per song, saved by LibraryController.record_listening.
-- Listening from before this migration isn't known, so every song starts at 0.
ALTER TABLE songs ADD COLUMN listened REAL NOT NULL DEFAULT 0;
