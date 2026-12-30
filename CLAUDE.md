# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

TUIMusic is a terminal music player built on Textual (Python 3.14 in CI, which runs on Ubuntu and Windows).

## Commands

```powershell
pip install -r requirements.txt -r requirements-dev.txt
textual run --dev main.py                 # run the app
textual serve --dev main.py               # serve it in a browser (scripts/run_web.*)
pytest --cov=app                          # full suite, as CI runs it (scripts/run_tests.*)
python -m pytest tests/integration/test_database_claude.py::TestPlaylist -q -p no:cacheprovider
python -m pytest tests/formal -q -p no:cacheprovider   # Hypothesis library-sync property check
python scripts/bench_song_list.py --songs 5000          # song-list and playback benchmark, in a temp folder
```

`pytest.ini` sets `asyncio_mode = auto`, `testpaths = tests` and `pythonpath = .`, so async tests need no marker and run from the repo root.

The app opens `database.db`, `config.toml` and `tuimusic.log` relative to the current directory. Running it from the repo root uses the owner's real library and config, which are in the root. To check behavior in the real app, use the `verify-tui-music` skill (`.claude/skills/verify-tui-music/`), which runs in an isolated temp data dir.

Localization uses Babel: `scripts/run_l10n.* <lang>` extracts strings into `locales/messages.pot` and inits a locale.

## Architecture

**Entry point and services.** `main.py` defines `TUIMusic(App)`. It holds the shared services that every widget reaches through `self.app`: `db` (`Database`), `ap` (`AudioPlayback`, `just_playback`), `cf` (`Configuration`, a typed property wrapper over `config.toml` that saves on every set), `rp` (Discord Rich Presence), `mo` (`MessageOrchestrator`) and `library` (`LibraryController`).

**Screen flow.** `on_mount` pushes `loading`. The loading screen posts `AppStart`. The orchestrator then pushes `first-setup` (when `cf.first_start`) or `main`. Finishing setup posts `AppRestart`, which switches to `main`. There must be only one `MainScreen` instance. Code that refreshes it goes through `self.app.get_screen("main")`, never `self.app.query_one`, which searches the wrong screen.

**Messages.** App-level messages live in `app/core/textual/messages.py` (`AppStart`, `AppExit`, `AppRestart`, `AppReset`, `DatabaseUpdate`). All of them are handled in one place, `app/core/orchestrator.py`. After a write, post `DatabaseUpdate(target)` with `"songs"`, `"albums"`, `"playlists"` or `"all"`. `DatabaseUpdate("songs", song_id=...)` updates that one row in place in every `SongTable` and `SongList` instead of rebuilding.

**Data layer.** Widgets read through `self.app.db.get_*` and write only through `self.app.library` (`app/core/controller.py`). Each controller method writes through `Database`, then posts the matching `DatabaseUpdate`, so a write never needs its own refresh. The controller is safe on any thread. Its counters, import, update, purge and reset block, so call them from a `@work(thread=True)` worker, and hop back with `call_from_thread` only to notify.
- `app/core/models.py`: plain dataclasses (`Song`, `Album`, `Artist`, `Playlist`), never mapped to the DB. `Song.from_file` reads tags with mutagen.
- `app/core/database.py`: the only code that runs SQL (stdlib `sqlite3`, no ORM). Opens a new connection per operation. Plays and completions use the atomic `increment_plays` and `increment_completions` methods, never `update_song(song, "plays", song.plays + 1)` from a snapshot.
- Migrations: numbered scripts in `app/core/migrations/`, tracked with `PRAGMA user_version`. The runner in `Database._migrate` backs up `database.db` to `database.db.bak-v<from>` first. Each migration runs in one transaction and can be followed by a Python data step (see `0002_album_identity`). Albums are keyed by `(name, album artist)`. Startup must never drop tables. Schema changes go in a new migration, never by editing an applied one.

**Play counting.** `app/core/tracker.py` holds `PlayTracker`, a pure state machine with no Textual or audio imports. `MainScreen` drives it from its own `set_interval` (separate from `ui_timer`, which pauses during seeks). It follows the last.fm rule: a play counts after `min(duration/2, 240 s)` of wall-clock listening, and tracks of 30 s or less count at completion. Selecting a song does not count a play.

**UI.** `app/ui/main.py` (`MainScreen`: tabbed pages plus `PlaybackInfo`), `app/ui/pages/*` (one file per tab), `app/ui/modals.py` and `app/ui/components/`. The album and playlist tables share `SongTable` (`components/song_table.py`, a DataTable), which keeps the cursor across refreshes. The songs tab's list is `SongList` (`components/song_list.py`), which draws only the rows on screen straight from a list of songs, in DataTable's look and keys. Both play through `SongPlayer.play_song`. Styles are `.tcss` files under `app/ui/styles/`. Every new one must be added to `TUIMusic.CSS_PATH`. `MainScreen.lay_out_tabs` lays out each tab in `PRESIZED_TABS` once at startup, so a new tab goes in that list. The footer is `StableFooter` (`components/footer.py`), which rebuilds only when its keys change. Don't rely on a tab's Show event alone: Textual can lose it, so the Albums grid also builds on `TabActivated`. A build that adds hundreds of widgets calls `self.screen.settle()`: once building goes quiet, `MainScreen` freezes long-lived objects out of the garbage collector's walk (`freeze_long_lived` in `app/core/helpers.py`).

**Online integrations** (`app/core/online/`): Last.fm, ListenBrainz, MusicBrainz, LRCLIB lyrics and Discord presence. Each is gated by a `cf` flag.

## Tests

- `tests/unit/`: pure logic.
- `tests/integration/`: real `Database` on temp files, and Textual pilot tests. `tests/integration/conftest.py` provides `make_harness_app(*widgets)`, which mounts a page in a `HarnessApp` with `fake_db`, `fake_library`, `fake_ap` and `fake_rp` (`create_autospec(..., spec_set=True)`) and a real `Configuration` on a temp `config.toml` (`real_cf`). Never instantiate the real `AudioPlayback` or `RichPresence` in tests: they open an audio device and Discord IPC.
- `tests/formal/test_library_sync.py`: Hypothesis state machine for import and update. The `verify-library-sync` skill explains it. Re-run it when touching `import_library`, `update_library`, `add_song`, `delete_song`, `Song.from_file` or `SONG_EXTENSIONS`.
- Write TOML paths in tests with `Path.as_posix()`. A Windows backslash path breaks TOML parsing.
- Four folders-view `st_birthtime` failures on some platforms are known and out of scope.

## Current work

`PLAN.md` (the data layer) and `docs/PERFORMANCE_PLAN.md` (large libraries) are done. Read `PLAN.md` before changing the data layer or write paths, and `docs/PERFORMANCE_PLAN.md` before changing the song list, the playback bar or the garbage-collector freeze. Defect write-ups are in `docs/DEFECT_REPORT*.md`.

## Versioning

Version strings look like `v0.0.1-10-271-A`: major.minor.patch, revision, build number (days since 2025-12-07), and a flag (`A`, `B`, `RC`, or none for a release). The build info lives only in `_defaults()` in `app/core/config.py`. Bump it by hand.
