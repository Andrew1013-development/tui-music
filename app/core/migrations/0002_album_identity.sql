-- An album is identified by its name and album artist. SQLite can't add a table
-- constraint in place, so rebuild the table. Database._rebuild_albums then
-- re-reads the tags of every song in the same transaction.
CREATE TABLE albums_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    year INTEGER,
    artist_id INTEGER, -- the album artist

    UNIQUE (name, artist_id),
    FOREIGN KEY (artist_id) REFERENCES artists(id) ON DELETE CASCADE
);
INSERT INTO albums_new (id, name, year, artist_id) SELECT id, name, year, artist_id FROM albums;
DROP TABLE albums;
ALTER TABLE albums_new RENAME TO albums;
