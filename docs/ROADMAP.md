# Roadmap

Last audited on 2026-12-29 (build 387) against the `library-controller` branch, and brought up to date on 2026-12-30 (build 388) when the performance work reached `main`. Each open item says what is left. Effort is in focused dev-days, tests included.

Status: `[x]` done · `[~]` partly done · `[ ]` not started

## Near future - v1.0.0 (initial release)

Revision 10 (work-in-progress):
- [x] (Database) Data layer rework, see `PLAN.md`: stdlib `sqlite3` migrations tracked with `PRAGMA user_version` (with backups), albums keyed by name and album artist, play counting by listening time (the last.fm rule), one `MainScreen`, and `LibraryController` owning every write. Done on 2026-12-29.
- [~] Online integrations
    - [x] Discord Rich Presence. Connects only while `rich_presence` is on, and the Settings switch takes effect at once. Updates only on play, pause, resume, seek, loop and end, merged to at most one every 4 s.
    - [~] LRCLIB (lyrics). Fetching and synced parsing work, nothing is fetched while `lrc` is off, a request gives up after 5 s to connect or 10 s to answer, and plain lyrics show when there are no synced ones. Left: cache results and scroll to the current line. Fix, 1–1.5.
    - [ ] last.fm (scrobbling). Stub only. Scrobble on `PlayCounted` from `PlayTracker`, send now-playing, and keep an offline queue shared with ListenBrainz. The API key and secret are committed in `app/core/online/last_fm.py`. Rotate them and load them from outside the source. 3–5.
    - [ ] ListenBrainz (scrobbling). Stub only. Needs a user token and a submit call, reusing the last.fm queue. 1–1.5.
    - [ ] MusicBrainz (metadata). Stub only. Decide what it fetches (tags, AcoustID, cover art) before building it. Plan, then 3–5.
- [ ] Now Playing screen. Depends on queues. 2–3.
- [ ] Queues. `PlaybackQueue` is a stub and "Add to queue" does nothing. F1, F2, shuffle and a song that ends move through the Songs tab only, even when the song came from an album or a playlist. Now Playing depends on this, so build it first. 4–6.

Revision 11:
- [~] (UI) Loading screen. It moves on at once, but does no work yet. Run startup work here: migrations, config checks, and the `library_update` setting. 1–2.
- [ ] Search on albums, artists. The Artists page is a placeholder and the Genres tab is disabled, so the Artists page comes first. 3–4.5.
- [x] Shuffling algorithms. Balanced, True Random and Never repeat (`app/core/shuffle.py`). `F2` and a song that ends pick by them, and `F1` steps back. Done on 2026-12-30.
- [ ] Playlist export to M3U (consider import too). 0.5–1.5.
- [ ] Configuration export. 0.5–1.

Revision 12:
- [x] ~~(Database) Migration to SQLAlchemy + Alembic~~. Replaced by the stdlib migrations in `PLAN.md`. The owner ruled out an ORM on 2026-12-19.
- [~] (Database) Proper support for async operations / threaded workers. Import, update and play counting run in thread workers, and `LibraryController` is safe on any thread. Left: close connections (`DEFECT_REPORT.md` A10), and consider WAL mode and a busy timeout. 0.5–1.
- [~] (UI) Modals. Properties, create and edit playlist, add to playlist, context menu and quit exist. Reset asks for confirmation. Left: delete a playlist, remove a song from a playlist. 2–3.
- [ ] (UI) Design language. Plan, then apply. 4–7.

Revision 13:
- [ ] Metadata editor. Write tags with mutagen and re-resolve album identity through the controller. 5–8.

Revision 14:
- [x] (UI) First setup section. Milestones M1–M7 of `FIRST_SETUP_PLAN.md` are done (2026-12-29), S1 and S2 included. Data files still live in the folder TUIMusic is started from (D1, documented in `INSTALLATION.md`). 4–7.
- [x] Unit testing. 645 tests across unit, integration and a Hypothesis suite, `presence`, `lrc` and `audio` included, run in CI on Ubuntu and Windows.
- [ ] Songs download (yt-dlp + Spotify API). Plan first. Downloading carries legal and terms-of-service risk, and Spotify's API supplies no audio. Consider leaving it out of 1.0, or only importing a URL the user gives. 5–10.

Revision 15:
- [~] End-to-end testing. The `verify-tui-music` skill and the real-app pilot tests exist. `pytest-textual-snapshot` is installed but unused. Left: snapshot tests and real-app journeys in CI. 2–4.
- [ ] Audio EQs support. `just_playback` has no DSP, so this needs a new audio backend (miniaudio, mpv or GStreamer). Gapless playback, crossfade and ReplayGain need the same backend. Plan, then 8–15.
- [ ] CLI Interface. 2–4.

Revision 16:
- [ ] Animations. 1–3.
- [ ] Distribution with pip / pipx. Needs a `pyproject.toml` and a package name other than `app`. `database.db`, `config.toml` and `tuimusic.log` must move from the working directory to per-user data folders, with a migration for existing files. 3–5.
- [ ] Expanded commands on Keyboard Palette. There are no command providers yet, and `h` shows "Help menu will be implemented soon". 1–2.
- [~] Documentation. `docs/` covers architecture, configuration, schema, shortcuts and themes. Left: bring it up to date for 1.0. 2–4.

Revision 17:
- [ ] OS-specific integrations (media keys, notification centers, etc.). MPRIS on Linux, SMTC on Windows, Now Playing on macOS. 7–11.
- [ ] Album art / cover art display (platform-dependent). For example `textual-image`, with sixel and kitty support and a half-block fallback. 2–4.

Release:
- [ ] v1.0.0 release candidate: bug bash, changelog, version bump. 3–5.

### Not on the roadmap yet (found in the audit)
- [x] Reverse `test_row_selection_with_synced_lyrics_currently_shows_no_lines` in `tests/integration/test_songs_view_claude.py`. It is now `test_row_selection_with_synced_lyrics_shows_each_timed_line` and checks that the timed lines are displayed.
- [x] Drop the references to the deleted `utils/update_version.py`. The build info now lives only in `_defaults()` in `app/core/config.py`, and you bump it by hand.
- [x] Drop `CLAUDE.md`'s pointer to the deleted `scripts/run_app.*`.
- [x] `.github/workflows/formal.yml` now runs only `tests/formal`, and its setup step is labelled "Python 3.14".
- [x] The About page now reads library and Python versions at runtime, so they can't go stale.
- [x] Statistics shows the real listening time. It is tracked per song from migration 0003 on; listening from before it is not known.
- [x] `CHANGELOG.md` lists the unreleased changes.
- [ ] `pylast` and `watchfiles` are required but not used yet.
- [x] Large libraries scroll with stalls and searches take seconds: garbage-collector pauses, a 60 Hz playback-bar repaint, full table rebuilds and an Albums grid mounted at startup. Fixed on 2026-12-30 in the `performance-plan` branch, Phases 0–7 of `docs/PERFORMANCE_PLAN.md`, the virtual song list included. Every target there is met at 10,000 songs (benchmark: `scripts/bench_song_list.py`). The owner checked it in Windows Terminal with their own library (0.2): smooth, once `d0676e7` fixed the Albums grid and two scrolling costs. Merged into `main` on 2026-12-30.

### Proposed changes to the order (owner to decide)
These are suggestions from the 2026-12-29 audit. Nothing has been moved yet.
- Build queues first in Revision 10, because Now Playing depends on them, and shuffle, auto-advance and resume cover only the Songs tab until then.
- Move MusicBrainz to Revision 13, next to the metadata editor.
- [x] Pull first-setup fixes S1, S2 and S5 into Revision 10 (done in `first-setup-m2`).
- Decide the audio backend during Revision 12, before Revision 15 needs it.
- Move pip / pipx distribution earlier, before anyone else has data files in the old locations.
- Leave songs download out of 1.0.

### Estimates (2026-12-29)
Remaining work is about 73–131 dev-days, roughly 100 at the midpoint. A typical revision is about 12 dev-days. Revisions 10, 14 and 15 are about twice that. Build numbers count days since 2025-12-07.

| Pace | Revision 10 | v1.0.0 |
|---|---|---|
| Focused (~4 dev-days a week) | late Jan to mid Feb 2027 (build ~411–430) | May to Aug 2027 (build ~514–616) |
| Part-time (~2 dev-days a week) | Feb to Mar 2027 (build ~436–474) | Sep 2027 to Mar 2028 |
| Past pattern (~1.2 dev-days a week) | Mar to May 2027 (build ~468–532) | Feb 2028 to Jan 2029 |

The ranges are widest for Revisions 12, 15 and 17. Three decisions are still open: the audio backend, the design language, and whether songs download stays.

## Distant future - v1.0.x
- [ ] Auto-update mechanism
- [x] ~~Alembic for schema migrations~~. Replaced by the stdlib migrations in `PLAN.md`.

### Ideas from other players (not scheduled)
- Watch-folder auto-rescan (Dopamine, foobar2000, MusicBee). `watchfiles` is already a dependency.
- Smart playlists from rules such as plays, completions and year (Dopamine, MusicBee, Apple Music, foobar2000).
- Query-syntax search such as `artist:x year>2010` (cmus, foobar2000).
- Favorites, love and ratings, optionally synced to last.fm (kew, Dopamine, MusicBee).
- Year-in-review listening stats (Spotify Wrapped, Apple Music Replay, last.fm).
- Local `.lrc` sidecar and embedded lyrics before going online (rmpc, kew).
- Auto-resume of the last queue (kew, Musicolet). The last song and position already come back (`remember`, `resume`); a queue needs queues first.
- Multiple queues (Musicolet).
- Run a user script on song change (cmus, ncmpcpp, rmpc).
- Remote control from another terminal or a daemon (cmus, MPD with rmpc or ncmpcpp, termusic, musikcube).
- Play-by-search from the command line, such as `tuimusic nirvana` (kew).
- Gapless playback, ReplayGain and crossfade (kew, foobar2000, MusicBee, Plexamp). Needs the new audio backend.
- Spectrum visualizer (kew, ncmpcpp, Winamp). Needs the new audio backend.
- Themes generated from album art colours (kew, Plexamp).
- Tag editor that fetches lyrics and covers (termusic, MusicBrainz Picard, foobar2000).
- Internet radio streams (cmus, Strawberry, foobar2000).
- Library radio and auto-DJ (Plexamp, MusicBee, Spotify Radio).
- Podcasts (termusic).
- Sleep timer and A-B repeat (Musicolet, Poweramp, VLC).
- Configurable, vim-style keymap (cmus, ncmpcpp, rmpc, termusic).

# Historical changelog
Revision 8 (Build 27):
- [x] Database / schema migration to add future support for albums, artists and playlists

Revision 9 (Build 66):
- [x] Albums, artists and playlists support
- [x] (UI) Albums, artists and playlists pages
