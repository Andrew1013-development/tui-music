# Plan: controller layer and sqlite3 migrations for the database layer

Status: done on 2026-12-29. Every phase is complete. On 2026-12-23 the owner moved Phases 5 and 6 ahead of Phase 4, so the order is 5, 6, 4, 7. The phases keep their numbers. The facts and appendix below describe the code as it was on 2026-12-19.

## Goal

TUIMusic's data access gets three clear roles:

- **Models** (`app/core/models.py`): plain dataclasses (`Song`, `Album`, `Artist`, `Playlist`). They are snapshots that any widget or thread can hold. They are never mapped to the database.
- **Storage** (`app/core/database.py`, `Database`): the only code that runs SQL. It takes and returns dataclasses. Schema changes ship as numbered migrations tracked with `PRAGMA user_version`, using only the standard library.
- **Controller** (new `app/core/controller.py`, `LibraryController`, at `self.app.library`): owns every write. Each method writes through `Database`, then tells the visible UI to refresh. Widgets keep reading with `self.app.db.get_*`, but never write through it.

The change also brings in album identity by name and album artist, and play counting by listening threshold.

## Decisions

The owner made these during the interrogation on 2026-12-19.

- **Storage engine.** Stay on stdlib `sqlite3` with `PRAGMA user_version` migrations. There is no ORM. The SQLAlchemy and Alembic items in `docs/ROADMAP.md` are replaced by this plan.
- **Existing databases.** Only the owner's own databases exist. Upgrading in place is preferred, but a re-import is acceptable where noted.
- **Album identity.** An album is keyed by its name and its album artist. The migration rebuilds albums from each song file's tags and keeps song ids, plays, completions and playlist entries.
- **Play counting.** The last.fm rule. A track longer than 30 s counts one play once it has been listened to for half its length or 4 minutes, whichever comes first.
  - Tracks of 30 s or less count a play when they finish.
  - "Listened" means wall-clock time spent playing. Seeks and pauses add nothing.
  - With loop on, every pass counts: a play when it crosses the threshold, and a completion when it reaches the end.
- **Reads.** Widgets keep reading through `self.app.db.get_*`. Only writes move to the controller.
- **Delivery.** One branch, `db-controller`, with one commit per phase below. Each phase is verified before the next starts.

## Facts this plan relies on

These were verified by runs on 2026-12-19 (see the appendix):

- The 6 `DROP TABLE IF EXISTS` lines now at the top of `schema.sql` make every launch fail on a populated `database.db` with `IntegrityError: FOREIGN KEY constraint failed`. On some databases they commit partway and leave the file unopenable.
- The app holds two `MainScreen` instances. `get_default_screen()` builds one, and `AppStart` pushes a second (`push_screen("main")`). `MessageOrchestrator` uses `self.app.query_one`, which searches the default, hidden screen. So `DatabaseUpdate` refreshes a screen the user can't see.
- Setting `SongsView.songs` rebuilds the table (`update_view` calls `self.clear()`), which moves the cursor to row 0.
- `update_song(song, "plays", song.plays + 1)` from a stale snapshot loses counts. Two selections give 1 play, not 2.
- `"completions"` is not in `SONG_ATTRIBUTES`, so writing it raises `ValueError: invalid key`. `PlaybackInfo.finish_progress` has no caller, so completions are never counted.
- `AppReset` crashes, because `purge_library()` requires a `finish_callback`.
- `add_playlist` and `update_playlist` log errors and return `None`. Renaming a playlist to a taken name fails while its description still changes.
- On Windows, 70 integration tests error before running. `_CONFIG_TOML_TEMPLATE.format(library_path=str(tmp_path))` writes backslashes into TOML, which raises `TomlDecodeError: Reserved escape sequence`.
- Some tests pin current bugs as expected behavior, for example `test_update_song_completions_is_rejected` and the `pytest.raises(IndexError)` tests for files with no extension.

## Phases

### Phase 0: Safety and a working baseline

1. ~~Remove the `DROP TABLE` lines from `schema.sql`.~~ Done on 2026-12-19, at the owner's request. They were not intentional. `schema.sql` matches commit `b667167` again, and a copy of the owner's `database.db` survived two launches. Startup must never drop tables.
2. In `tests/integration/conftest.py`, write `library_path` as `tmp_path.as_posix()` so the TOML is valid on Windows.
3. Record the baseline: `python -m pytest tests -q -p no:cacheprovider`. The four folders-view `st_birthtime` failures are platform issues and out of scope.

**Done when:** the whole suite runs on Windows with no errors, and a copy of the owner's `database.db` survives two launches.

### Phase 1: Fix the storage bugs the controller depends on

**Status:** done on 2026-12-23. Steps 1–2 and the `@FINDING` markers were already done with the first-setup fixes. `finish_progress` still has no caller, so completions stay at 0 until Phase 5.

1. Read extensions with `os.path.splitext(f)[1].lower()` in `scan_library`, `import_library` and `update_library`. Make `Song.from_file` match extensions case-insensitively.
2. In `Song.from_file`, catch `mutagen.MutagenError` for corrupt or truncated files, so one bad file can't abort an import.
3. Fix `get_all_playlists`: compute duration with `SUM(s.duration)`, not `SUM(s.id)`.
4. Add `completions` to `SONG_ATTRIBUTES`.
5. Turn the bug-pinning tests around so they assert the correct behavior. In `tests/formal/test_library_sync.py`, remove the `@FINDING` markers on the tests that now pass.

**Done when:** the suite is green, and `python -m pytest tests/formal -q -p no:cacheprovider` shows 5 passed.

### Phase 2: Migration runner (sqlite3, `PRAGMA user_version`)

**Status:** done on 2026-12-23. Where it differs from the steps below:

- `schema.sql` became `app/core/migrations/0001_baseline.sql`. `Database` finds the scripts next to its own file, so tests and helpers copy nothing.
- `update_playlist_fields` replaced `update_playlist`, which had no other caller. The create and edit modals already show the duplicate-name error and stay open (part of Phase 4 step 4), because an uncaught error would crash the app.
- `increment_plays` and `increment_completions` have no callers until Phase 5.
- The runner only runs `.sql` scripts, with foreign keys on. Phase 6 needs a Python data step and a table rebuild, so it must extend the runner.
- The owner's `database.db` now holds 932 songs, not 173. A copy went from version 0 to 1 with every row identical.

1. Add `app/core/migrations/` with numbered scripts (`0001_baseline.sql`, ...) and a runner in `Database.__init__`, replacing `_init_tables`.
2. `0001_baseline` is today's schema without the DROPs.
   - **Empty file:** create the tables.
   - **Current-shape tables but `user_version = 0`:** stamp version 1 and leave the data alone.
   - **Older v0.0.1 shape** (a single `songs` table with no `id` column): back the file up and stop with a message asking the user to re-import. This is acceptable, since only the owner's databases exist.
3. Before applying any migration, copy `database.db` to `database.db.bak-v<from>`. Apply each migration in its own transaction, together with its `user_version` bump.
4. Make write failures visible to the caller.
   - `add_playlist` raises `DuplicatePlaylistError` instead of returning `None`.
   - A new `update_playlist_fields(playlist_id, name, description)` changes both fields in one transaction, or raises.
   - New atomic counters `increment_plays(song_id)` and `increment_completions(song_id)` run `SET x = x + 1` and return the new value.
5. Keep `schema.sql` only as a generated reference, or delete it. Tests and helpers copy the migrations directory instead.

**Done when:**
- Migration tests cover an empty file, a current-shape unstamped file and a v0.0.1 file, plus re-running the runner, which must change nothing.
- A copy of the owner's `database.db` upgrades with its 173 songs, plays and playlists intact.

### Phase 3: One MainScreen, so refreshes reach the visible screen

**Status:** done on 2026-12-23. Steps 1–2 came with the first-setup fixes (A8 in `docs/DEFECT_REPORT_FIRST_SETUP.md`). Notes on step 3:

- The songs, album and playlist tables share `SongTable` (`app/ui/components/song_table.py`), which keeps the cursor and updates one row.
- Typing in the search box still moves the cursor to the top, so Enter plays the best match. Opening a different playlist also starts at the top. If the highlighted song is gone after a refresh, the cursor goes to the top.
- Nothing sends `DatabaseUpdate` with a `song_id` until Phase 5.
- The playlist sidebar and the album grid still lose their highlight when they refresh.

1. Make `TUIMusic.get_default_screen()` return a blank `Screen()`, so `MainScreen` is built only once, by `push_screen("main")`.
2. Make `MessageOrchestrator` refresh through `self.app.get_screen("main")`, not `self.app.query_one`.
3. Make each refresh keep the user's place.
   - `SongsView.update_view` (and the album and playlist song tables) remember the cursor's row key and restore it after a rebuild.
   - `DatabaseUpdate` gets an optional `song_id`. When it is set, the orchestrator updates that song's cells in place (plays, completions) instead of rebuilding the table.

**Done when:** a pilot test on the real `TUIMusic` checks that `app.screen_stack` holds one `MainScreen`, and that a write plus `DatabaseUpdate("playlists")` changes the visible `#playlists_sidebar`. Another test checks that the cursor stays on its row after a play is counted.

### Phase 5: Play counting by listening threshold

**Status:** done on 2026-12-23. Where it differs from the steps below:

- `tick` also takes `active`, which is false only once the song has ended. That tells an end from a pause. `seeked` takes the new position, so a jump back isn't taken for a loop.
- Seeking past the end completes the pass. It counts a play only for tracks of 30 s or less.
- The three song tables shared the same play code, so it moved into `SongTable.play_song`, which also starts the tracker.
- The counter writes run in a thread, because an import can hold the database for seconds. If a write fails (song removed, database busy), the count is logged and dropped. Phase 4 step 5 must keep these writes off the app thread.
- Purging the library stops the tracker, because song ids restart from 1.
- A song of unknown length that ends before 30 s gets a completion but no play.

1. Add a new `app/core/tracker.py` with a pure `PlayTracker` that has no Textual or audio imports. It takes `start(song_id, duration)`, `tick(now, position, playing)`, `seeked()` and `stop()`, and returns `PlayCounted` and `Completed` events.
   - **Listened time** grows by wall-clock time between ticks, only while playing. A `seeked()` call stops the position jump from counting.
   - **Threshold:** a track longer than 30 s counts once listened time reaches `min(duration / 2, 240)`, once per pass. A track of 30 s or less counts a play at completion.
   - **Completion:** a pass completes when it reaches the end. That means the position wraps back near 0 with loop on, or playback stops at the end.
   - **Loop:** each pass resets listened time and can count again.
2. Run the tracker from its own `set_interval` on `MainScreen` (4 Hz is enough). The current `ui_timer` pauses during seeks, so it can't drive the tracker. Each event calls `increment_plays` or `increment_completions` and posts `DatabaseUpdate("songs", song_id=...)`. Phase 4 moves these calls into the controller.
3. Selecting a song no longer counts a play. Remove the plays write from `PlaybackInfo.update_info`, and delete `finish_progress` if nothing else calls it. Also remove the `song.plays + 1` cell updates on selection in the songs, album and playlist tables (moved here from Phase 4): the in-place refresh from Phase 3 replaces them.
4. Unknown duration (`0.0`, for example WAV files today, which `Song.from_file` doesn't parse): count a play after 30 s listened, and a completion when playback stops at the end. This is the default chosen here; the owner can override it.
5. Tests:
   - Unit tests for each rule.
   - A Hypothesis property test feeding random tick, pause and seek sequences, checking that plays never exceed passes, that seeks add no listened time, and that no play counts before the threshold.

**Done when:**
- The tracker tests pass.
- A verify-tui-music journey on a real MP3 or FLAC longer than 30 s shows plays still 0 after selecting, then 1 after the threshold (`db.json`).

### Phase 6: Album identity (name and album artist)

**Status:** done on 2026-12-23. Notes:

- The runner can now follow a script with a Python data step in the same transaction. It turns foreign keys off for the table rebuild and checks every reference before committing.
- A song also stays on its current album when its tags can't be read or name no album. Songs that had no album before stay without one.
- An album artist tag with several names is kept as one artist, for example "BoyWithUke, Oliver Tree".
- On a copy of the owner's `database.db`, 118 albums became 121, and every song, play and artist link was identical. The first launch re-reads all tags: 1 to 13 s for 748 songs, depending on the disk cache.
- Rebuilt albums get new ids, so the album grid (sorted by id) changes order.

1. Migration `0002_album_identity`: add `UNIQUE(name, artist_id)` to `albums`, rebuilding the table, because SQLite can't add that constraint in place.
2. Data step, inside the same migration's transaction:
   - Re-read each song's tags with `Song.from_file`.
   - Resolve the album artist: TPE2 or ALBUMARTIST, falling back to the first track artist.
   - Re-point `songs.album_id` to the album for that name and album artist, then delete albums left with no songs.
   - Keep song ids, plays, completions and playlist rows.
   - Keep a song whose file is missing on its current album.
3. Make `add_song` look albums up by name and album artist.

**Done when:**
- A migration test where two artists both have "Greatest Hits" ends with 2 albums, and every song keeps its plays and playlist entries.
- A copy of the owner's `database.db` migrates with no lost songs.

### Phase 4: `LibraryController`

**Status:** done on 2026-12-29, on branch `library-controller` (PR #3 merged `db-controller` into `first-setup`). Where it differs from the steps below:

- Step 5 is reversed: the controller is safe on any thread, and blocking calls run in thread workers. Phase 5 needs the counters off the app thread, and an import must not freeze the UI. Each `Database` call opens its own connection, and `App.post_message` is thread-safe. Workers hop back with `call_from_thread` only to notify.
- The controller returns results instead of taking callbacks: `import_library` returns the count, and `update_library` returns the songs added, removed and updated. `Database.purge_library` keeps its callback; the controller passes a no-op.
- Settings' Update now runs in a thread worker, like Import. Before, it blocked the UI.
- A `"playlists"` refresh also redraws the open playlist in the details pane, so an edit or an added song shows at once.
- The orchestrator skips refreshes until `MainScreen` is mounted, because first setup imports through the controller before it exists.
- The edit modal now confirms a save. Adding a song that is already in the playlist is still logged and ignored by `Database.add_song_to_playlist`, with no message to the user.

1. Add `app/core/controller.py` with `LibraryController(app)`, created in `TUIMusic.__init__` as `self.library`. Each method writes through `Database`, then posts `DatabaseUpdate` to the app:

   | Method | Writes through | Refresh |
   | --- | --- | --- |
   | `record_play(song_id)` | `increment_plays` | `DatabaseUpdate("songs", song_id=...)` |
   | `record_completion(song_id)` | `increment_completions` | `DatabaseUpdate("songs", song_id=...)` |
   | `create_playlist(name, description)` | `add_playlist`; raises on a duplicate | `"playlists"` |
   | `edit_playlist(playlist_id, name, description)` | `update_playlist_fields` | `"playlists"` |
   | `add_song_to_playlist(song_id, playlist_id)` | `add_song_to_playlist` | `"playlists"` |
   | `import_library(path, ...)` and `update_library(path, ...)` | the same `Database` methods | `"all"` |
   | `purge_library()` | `purge_library` (callback made optional) | `"all"` |
   | `reset()` | `cf.reset_config()` and `purge_library` | `"all"` |

2. Move every write call site to the controller. The 2026-12-19 inventory:
   - `MainScreen.count_event` in `app/ui/main.py` (plays and completions, added by Phase 5)
   - `modals.py:92` (create), `modals.py:125-126` (edit) and `modals.py:150` (add to playlist)
   - `settings.py:187`, `settings.py:196` and `settings.py:203` (import, update and purge)
   - `first_setup.py:305` (import)
   - `orchestrator.py:43-44` (reset)

3. ~~Remove the separate `song.plays + 1` cell updates.~~ Moved to Phase 5 step 3.
4. The modals tell the user what actually happened: the success notice shows only when the controller returns, and a duplicate name shows an error.
5. Threads: background workers (`@work(thread=True)`) call the controller through `self.app.call_from_thread`. The controller is used only on the app thread.
6. Tests: `HarnessApp` in `tests/integration/conftest.py` gets `library = create_autospec(LibraryController, instance=True, spec_set=True)`. UI tests that check `fake_db` write calls switch to checking controller calls. The controller gets its own tests, with a real temp `Database` and a recorded `post_message`.

**Done when:**
- `grep -rnE "self\.app\.db\.(add_|update_|delete_|purge|import_)" app/ui` finds nothing.
- The suite is green.
- The verify-tui-music create-playlist journey passes, including the sidebar step that fails today.

### Phase 7: Verify and record

**Status:** done on 2026-12-29. Results:

- Full suite: 315 passed. Formal check (`tests/formal`): 5 passed.
- verify-tui-music journeys: playback (play, loop, shuffle, volume, next and a relaunch), create playlist (create, sidebar, back, relaunch) and settings (`remember` toggle survives a relaunch) all pass.
- Play counting in the real app: a 20 s seed song of unknown length finished with plays 0 and completions 1. A 35 s silent WAV added through Settings > Update showed plays 1 after 33 s, in `db.json` and in the visible row.
- `tests/formal/test_library_sync.py` now drives `LibraryController`, the app's write path, instead of `Database` writes. A scratch break of `LibraryController.update_library` was caught, then reverted.
- `docs/ROADMAP.md` had already dropped the SQLAlchemy and Alembic items in the 2026-12-29 audit, so this phase only marked the data layer item done.

1. Run the full suite, the formal check (`tests/formal`, 5 passed) and the verify-tui-music journeys for playback, create playlist and settings.
2. Bring the sync point in `.claude/skills/verify-library-sync/SKILL.md` up to date: add the migration runner and the controller to its coverage table, and record new file hashes.
3. Update `docs/ROADMAP.md`: remove "Migration to SQLAlchemy + Alembic" and "Alembic for schema migrations", and add this work. Add a line to `docs/CHANGELOG.md`.

## Out of scope

- An ORM (SQLAlchemy, Peewee) or async database access.
- Migrating v0.0.1 databases in place. They are backed up and the user is asked to re-import.
- The other UI bugs found on the way, which are separate work: the folders-view `st_birthtime` failures, and lyrics lookups running with `lrc = false`.

## Appendix: interrogation findings (2026-12-19)

Adversaries ran on Opus (medium effort) and on the session model. The Fable seat failed, because Fable 5.2 needs usage credits. I reran every finding below myself.

| Finding | Command (adversary worktree) | Observed | Plan phase |
| --- | --- | --- | --- |
| `schema.sql` DROPs break startup | `Database(copy of database.db)` | `IntegrityError: FOREIGN KEY constraint failed` | 0 |
| Two MainScreens; refresh hits the hidden one | `pytest tests/integration/probes/test_p4_two_mainscreens.py -s` | `screen stack: ['MainScreen', 'MainScreen']`, visible sidebar `[]` | 3 |
| Refresh moves the cursor to row 0 | `python probes/p4_cursor.py` | `cursor before refresh: 12` and `after: 0` | 3 |
| Lost play counts from stale snapshots | `python probes/p3_lost_update.py` | `plays after 2 selections: 1 (expected 2)` | 2, 4 |
| Completions can't be written and are never triggered | same probe; `grep finish_progress` | `ValueError: invalid key`; no caller | 1, 5 |
| Reset crashes | `python probes/p7_reset.py` | `TypeError ... missing 1 required positional argument: 'finish_callback'` | 4 |
| Playlist edit half-applies; failures invisible | `python probes/p6_edit_partial.py` | `[('Chill', 'new desc'), ('Gym', 'old')]`; returns `None` | 2, 4 |
| v0.0.1 databases crash on read | `python probes/p2_legacy.py probes/schema_nodrop.sql` | `OperationalError no such column: s.id` | 2 |
| Integration harness broken on Windows | `pytest tests -q --ignore=tests/formal` | `165 passed, 3 xfailed, 70 errors` | 0 |
| Uppercase extensions deleted on update (known) | `python probes/p6_case.py` | `after update : 0 songs, plays 0` | 1 |

Dropped:
- **Opus adversary, 2 findings:** foreign keys off under SQLAlchemy, and about 300 ms added at startup by SQLAlchemy plus Alembic. Both are about the ORM, which the owner ruled out.
- **Session-model adversary, 1 finding:** "the ORM swap is not invisible to tests". It is kept in reduced form as Phase 4 step 6.

The adversary worktrees are `.claude/worktrees/agent-abdb0dcb59dca4c42` and `.claude/worktrees/agent-a54872d103df1af20`.
