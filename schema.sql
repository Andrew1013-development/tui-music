CREATE TABLE IF NOT EXISTS artists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    description TEXT
);
CREATE TABLE IF NOT EXISTS albums (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    year INTEGER,
    artist_id INTEGER, -- usually albums are associated with 1 person only
    
    FOREIGN KEY (artist_id) REFERENCES artists(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS songs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    artist TEXT,
    album_id INTEGER,
    track_number INTEGER,
    year INTEGER,
    plays INTEGER NOT NULL DEFAULT 0,
    completions INTEGER NOT NULL DEFAULT 0,
    duration REAL,
    filepath TEXT UNIQUE NOT NULL,

    FOREIGN KEY (album_id) REFERENCES albums(id)  
);
CREATE TABLE IF NOT EXISTS playlists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT "",
    created DATETIME DEFAULT (unixepoch('now'))
);
CREATE TABLE IF NOT EXISTS song_to_playlist (
    song_id INTEGER,
    playlist_id INTEGER,
    song_order INTEGER,
    -- composite primary key -> allow for multiple songs in multiple playlists
    PRIMARY KEY (song_id, playlist_id),
    -- foreign keys on delete -> automatic cleanup on orphan rows
    FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE,
    FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS song_to_artist (
    song_id INTEGER,
    artist_id INTEGER,
    -- composite primary key -> allow for multiple songs belonging to multiple artists
    PRIMARY KEY (song_id, artist_id),
    -- foreign keys on delete -> automatic cleanup on orphan rows
    FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE,
    FOREIGN KEY (artist_id) REFERENCES artists(id) ON DELETE CASCADE
);
