# Roadmap

## Near future - v1.0.0 (initial release)
Revision 10 (work-in-progress):
- [ ] Online integrations - in progress
    - [ ] Discord Rich Presence - in progress
    - [ ] LRCLIB (lyrics) - in progress
    - [ ] last.fm (scrobbling)
    - [ ] ListenBrainz (scrobbling)
    - [ ] MusicBrainz (metadata)
- [ ] Now Playing screen
- [ ] Queues

Revision 11:
- [ ] (UI) Loading screen - in progress
- [ ] Search on albums, artists
- [ ] Shuffling algorithms
- [ ] Playlist export to M3U
- [ ] Configuration export

Revision 12:
- [ ] (Database) Migration to SQLAlchemy + Alembic
- [ ] (Database) Proper support for async operations / threaded workers
- [ ] (UI) Modals - in progress
- [ ] (UI) Design language

Revision 13:
- [ ] Metadata editor

Revision 14:
- [ ] (UI) First setup section - in progress
- [ ] Unit testing
- [ ] Songs download (yt-dlp + Spotify API)

Revision 15:
- [ ] End-to-end testing
- [ ] Audio EQs support
- [ ] CLI Interface

Revision 16: 
- [ ] Animations 
- [ ] Distribution with pip / pipx 
- [ ] Expanded commands on Keyboard Pallete 
- [ ] Documentation

Revision 17:
- [ ] OS-specific integrations (media keys, notification centers, etc.)
- [ ] Album art / cover art display (platform-dependent)

## Distant future - v1.0.x
- [ ] Auto-update mechanism
- [ ] Alembic for schema migrations

# Historical changelog
Revision 8 (Build 27):
- [x] Database / schema migration to add future support for albums, artists and playlists

Revision 9 (Build 66):
- [x] Albums, artists and playlists support
- [x] (UI) Albums, artists and playlists pages