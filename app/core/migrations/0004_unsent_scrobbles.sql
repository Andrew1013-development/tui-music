-- Plays last.fm hasn't answered yet, saved by LibraryController.save_scrobble. Each holds
-- the song's text, not its id: ids restart after a purge, and Update can delete the song.
CREATE TABLE unsent_scrobbles (
    id INTEGER PRIMARY KEY AUTOINCREMENT, -- never reused, so a late delete can't hit a newer play
    username TEXT NOT NULL COLLATE NOCASE, -- last.fm can return the name in another case
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    album TEXT NOT NULL DEFAULT '',
    album_artist TEXT NOT NULL DEFAULT '',
    track_number INTEGER,
    duration INTEGER, -- whole seconds
    started_at INTEGER NOT NULL -- Unix seconds, UTC
);
