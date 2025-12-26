CREATE TABLE IF NOT EXISTS songs (
    title TEXT,
    artist TEXT,
    album TEXT,
    album_artist TEXT,
    album_pos INTEGER,
    year INTEGER,
    plays INTEGER NOT NULL DEFAULT 0,
    duration REAL,
    filepath TEXT PRIMARY KEY
);
