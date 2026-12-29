# First-Setup Reliability: Audit and Milestone Plan

> **For agentic workers:** use superpowers:subagent-driven-development or superpowers:executing-plans to carry out this plan one milestone at a time. Steps use checkbox (`- [ ]`) syntax.

Date: 2026-12-29 · Written on `library-controller`, before Phase 4 of `PLAN.md` was committed · Status: **M1 to M7 done** (2026-12-29)

**Goal:** a new user, a returning user, and a user who pressed Reset can all get through first setup and land in a working app. Bad config, existing data, import errors and empty folders must not crash setup, mix two libraries or leave setup sounds and timers running.

**Architecture:** keep the 7-page `FirstSetupScreen` wizard and the `AppStart` → wizard → `AppRestart` → `MainScreen` flow. Each milestone fixes one failure class, with its own tests. Library writes go through `self.app.library` (Phase 4). Pages are never shared with other screens' state.

**Tech stack:** Textual 8.2.8, Python 3.14, stdlib `sqlite3`, `toml`, pytest + Textual Pilot.

**Background:** [DEFECT_REPORT_FIRST_SETUP.md](./DEFECT_REPORT_FIRST_SETUP.md) (2026-12-19) found 30+ issues, and most are fixed. This plan covers what is still open, plus new findings. New finding IDs start with **S**.

---

## 1. Where it stands

The happy path works. On a fresh install the wizard opens, theme and library folder are saved, the import runs in a thread, and finishing opens `MainScreen` with the import. 64 tests across `test_first_setup_claude.py`, `test_app_startup_claude.py`, `test_orchestrator_claude.py`, `test_setup_audio_claude.py` and `test_config_claude.py` pass today, including with the uncommitted Phase 4 changes.

The flow is not reliable yet. Leaving the happy path breaks it:

- Finishing setup leaves the wizard mounted, so **the setup music keeps looping under the main app** (S1).
- An empty, partial or corrupt `config.toml` crashes startup before any screen shows (S2). On Windows, so does a library path with an accent or non-Latin letters (S15).
- Re-running setup on a machine that already has a library merges the two libraries (S3).
- Reset deletes everything in one click, with no confirmation and no visible result (S5).
- Three of the seven pages are still placeholders (S8, S9).

## 2. Audit findings

Severity: **must** = breaks setup, loses data or is clearly visible to the user. **should** = wrong but recoverable. **nice** = cleanup.

| ID | Sev | Finding | Evidence | Milestone |
|---|---|---|---|---|
| S1 | must | **Finishing setup never unmounts the wizard.** `"first-setup"` is installed through `TUIMusic.SCREENS`, and Textual 8.2.8 `App._replace_screen` only removes a replaced screen when it is *not* installed. So `switch_screen("main")` suspends the wizard but leaves it mounted. `FirstSetupScreen.on_unmount` → `SetupAudioPlayback.teardown()` never runs, so `bgm.mp3` (present in `app/assets/setup/`) keeps looping in the main app. `SpinnerWithText`'s 1/60 s timer keeps redrawing forever. A later Reset → wizard would also reuse this stale instance (`_imported = True`, page 7). | Probe: a screen installed through `SCREENS` and replaced with `switch_screen` stays `is_mounted`, `on_unmount` does not run, and its interval keeps firing. The A7 status in the old report assumed `on_unmount` runs, which is not true. | M2 |
| S2 | must | **A bad `config.toml` bricks startup.** An empty file raises `KeyError: 'startup'`, a partial one (for example an older version's file) raises `KeyError: 'library'`, and a corrupt one raises `TomlDecodeError`. All three happen in `Configuration` before any screen, so the wizard cannot help. `save()` truncates then dumps (old A9, still open), and `reset_config()` saves 16 times, so a kill during a save produces the empty case. | Probe with an empty, a partial and a corrupt file in the scratchpad. | M1 |
| S15 | must | **A library path with non-ASCII characters breaks the config on Windows.** Found while doing M1. `save()` wrote with the locale encoding (cp1252) but `toml.load` reads UTF-8. `D:/Música` saved fine, then the next launch crashed with `UnicodeDecodeError`. `D:/音楽` raised `UnicodeEncodeError` during the save itself, after the file had already been truncated. | Probe on this machine (`cp1252`, UTF-8 mode off). | M1 |
| S3 | must | **Re-running setup over an existing library merges libraries.** `_imported` belongs to one wizard instance, and `import_library` skips paths already in the DB. Quit after importing folder A (`first_start` is still true), relaunch, pick folder B, and the library holds A + B. Deleting `config.toml` while `database.db` is kept does the same. | `LibraryScanningPage._import`, `Database.import_library`. | M4 |
| S4 | must | **An import error closes the app.** `run_worker(..., thread=True, exclusive=True)` keeps Textual's default `exit_on_error=True`. Any exception outside the per-file `try` (DB locked, `purge_library` failing, commit failing on a full disk) exits mid-wizard, and `importing` never resets. Not reproduced, inferred from code. | `LibraryScanningPage.start_scan`. | M3 |
| S5 | must | **Reset is one click and nothing seems to happen.** `#reset-button` posts `AppReset` with no confirmation. It deletes every song, playlist and play count and restores default settings. The user stays on `MainScreen` with an empty library and no message, and the song that was playing keeps playing. The wizard only appears on the next launch, and the live theme is not reset. Not driven in the app. | `settings.py` `reset`, orchestrator `AppReset` branch. | M5 |
| S6 | should | **A stale scan can win, and scanning starts too early.** `_refresh_scan` runs as a non-exclusive worker, so a slow scan of the old path that finishes last overwrites the new path's count. It also first runs at mount, because the `path_changed` watcher fires on init. That walks the default `~/Music` while the user is still on page 1. `scan_library` walks on the event loop, yielding once per directory. | `LibraryScanningPage.watch_path_changed`, `Database.scan_library`. | M3 |
| S7 | should | **An empty result is accepted with no explanation.** A folder with 0 supported files enables **Start scanning**, "imports" 0 songs, and finishes into an empty app. Only `mp3/flac/aac/wav` are counted (`SONG_EXTENSIONS`), so an `.m4a`/`.ogg`/`.opus` library shows `0 / 0 files` with no hint why. | `_refresh_scan`, `Database.SONG_EXTENSIONS`. | M3 |
| S8 | should | **The Playback and Online pages are text only** (old I5, I6). The Online page promises "download missing album art", which has no code. `cf.lrc`, `cf.rich_presence` and `cf.last_fm` are read only by Settings. `songs.py` calls `LRC.get_lyrics` and `song_table.py` calls `rp.update` without checking them, so wizard toggles would do nothing. | grep for `cf.lrc|rich_presence|last_fm`. | M6 |
| S9 | should | **All seven tips are placeholder text about aircraft, wingmen and special weaponry** (old I7). | `FirstSetupScreen.compose`. | M6 |
| S10 | should | **The stats card never fills in.** It stays at `Songs: ? / Albums: ? / Artists: ?`. `_finish` ignores `import_cnt` and only says "Importing complete." (old I8). | `StatsCard`, `_finish`. | M3 |
| S11 | should | **Tip keys are broken.** `TipCard`'s `escape` binding never fires because nothing in it can take focus (old R5). The footer shows `?` for a binding on `/`. `/` only works while focus is inside a page, not on the Previous/Next buttons. | `TipCard`, `Page.BINDINGS`. | M6 |
| S12 | nice | Dead code: the drive-switch `left`/`right` stubs in `file.py` (old R10), the commented-out `on_show` (R12), the unused `sfx_tip`/`sfx_navigate` with no `sfx_tip.wav` (A10/I9), and the spinner timer that runs while idle (R11). | | M7 |
| S13 | nice | Fixed `sleep(2.5)` in `LoadingScreen` and `ExitingScreen` (old I3). A setup run costs 5 s of waiting that does no work. | | M7 |
| S14 | nice | Docs and verify recipe are out of date. `CONFIGURATION.md` and `INSTALLATION.md` are empty. `KEYBOARD_SHORTCUTS.md` lacks the wizard and file-browser keys. The `features/first-setup.md` gotcha says there is no `bgm.mp3` (there is). Finish and Reset have never been driven together. | | M7 |

**Not checked in this audit:** a real-app run (code reading, tests and probes only). Linux/macOS at runtime. Quitting while an import thread runs. Layout at 80×24. Completing the wizard with the keyboard only. These are in the Review Focus list below.

## 3. Decisions for the owner

Each has a recommendation that the milestones assume. Change it here before the milestone starts.

| # | Question | Recommendation |
|---|---|---|
| D1 | Data files (`config.toml`, `database.db`, `tuimusic.log`) are relative to the working directory, so launching from another folder means a fresh wizard and a new empty DB. Fix now? | **No, give it its own plan.** It moves the owner's real data and touches every launcher script. Mention it in `INSTALLATION.md` (M7). **Decided by the owner (2026-12-29):** as recommended. The folder TUIMusic runs from is its installation folder and holds its runtime files; `INSTALLATION.md` says to start it from there. |
| D2 | The wizard opens and the DB already has songs. What happens? | **Ask, with "Keep them and add new files" selected.** "Replace them with this folder" purges first. (M4) |
| D3 | The chosen folder has 0 supported files. | **Allow finishing.** Keep **Start scanning** disabled, explain which formats are read, enable **Next**, and say on the last page that the library can be imported later from Settings. (M3) |
| D4 | What does the Online page offer? | **Only the 3 services with a config flag (LRCLIB, Discord, Last.fm), off by default, and make each flag actually gate its calls.** ListenBrainz and MusicBrainz have no flag, so leave them out. Drop the album-art promise. (M6) |
| D5 | Who writes the tip text? | **Draft below (M6). The owner approves or edits it before M6 merges.** |
| D6 | After Reset, open the wizard now or on the next launch? | **Now**, after a confirmation modal. (M5) |

## 4. Global constraints

Every milestone follows these on top of its own steps:

- One commit per milestone, verified before the next starts, the same rule as `PLAN.md`.
- **M1 can start now.** It only touches `app/core/config.py` and its unit tests, which Phase 4 does not edit. **M2–M7 start after the Phase 4 commit**, because they edit `first_setup.py`, `orchestrator.py`, `main.py` and `settings.py`, which Phase 4 is changing now.
- After Phase 4, every library write goes through `self.app.library` (`LibraryController`). `grep -rnE "self\.app\.db\.(add_|update_|delete_|purge|import_)" app/ui` must stay empty.
- Only one `MainScreen` exists. Refresh it through `self.app.get_screen("main")`.
- Add every new `.tcss` file to `TUIMusic.CSS_PATH`.
- Tests never create the real `AudioPlayback`, `RichPresence` or `Playback`. Use the fakes in `tests/integration/conftest.py` and `FakePlayback` in `tests/unit/test_setup_audio_claude.py`. Write TOML paths with `Path.as_posix()`.
- When a milestone touches `import_library`, `update_library`, `add_song`, `delete_song`, `Song.from_file` or `SONG_EXTENSIONS`, re-run `python -m pytest tests/formal -q -p no:cacheprovider` (5 passed).
- Regression gate for every milestone: `pytest --cov=app` stays green. The four known folders-view `st_birthtime` failures are out of scope.

## 5. Review Focus

These are inputs that no milestone's main tests cover and that a real user will hit. Each line is pinned by a test in the milestone named:

1. **The app is killed during an import.** Nothing partial is committed, and the next launch offers Keep/Replace. Test `test_interrupted_import_commits_nothing` (M4).
2. **A huge or slow library folder** (network share, drive root). The UI stays responsive because scanning runs in a thread. Manual check in M3 (time to the first spinner frame on a drive root), plus `test_count_for_latest_path_wins` (M3).
3. **An 80×24 terminal.** Every page's controls and the Previous/Next buttons are visible, and the tip card does not cover the input. `drive.py` snap at `SIZE = (80, 24)` (M7).
4. **Keyboard only.** Tab and Enter get through all 7 pages. Test `test_wizard_can_be_finished_with_keyboard_only` (M7).
5. **Non-ASCII and very long paths.** A folder like `Música/日本語/` with a 200-character file name scans, imports and shows in the spinner without crashing. Test `test_unicode_and_long_paths_import` (M3).

---

## 6. Milestones

### M1: A config file that cannot brick startup (S2, S15; old A9)

**Status:** done and committed on 2026-12-29 (`7f7bf31`). Where it differs from the steps below:
- S15 was added. `save()` writes UTF-8. A file that is not valid UTF-8 is read again in the locale encoding (what older versions wrote) and rewritten as UTF-8, so the user keeps their settings. Only a file that fails both is backed up. A UTF-8 BOM is accepted.
- A section that is not a table (for example `playback = 5`) is replaced with its defaults.
- `_create_config` is gone. The defaults live in `_defaults()` in `app/core/config.py`, and `CLAUDE.md` and `docs/ROADMAP.md` now point there. Module `__version__` is `v0.0.5`.
- An existing `build` block is kept, even when it is older than `_defaults()`, as before.
- Tests: 10 new ones in `TestDamagedConfigRecovery`, so 37 config tests pass.
- Real app (verify-tui-music, isolated data dirs). Each case was seeded with 3 songs, then its `config.toml` was replaced before relaunch:
  - Empty: the wizard opens with all 7 sections written.
  - Partial: `MainScreen` with 3 rows, `first_start = false` and the path kept, missing sections added.
  - Corrupt: the wizard opens, and `config.toml.bad-<time>` holds the original bytes.
  - cp1252-encoded with a `Música` path: `MainScreen` with 3 rows, and the file is rewritten as UTF-8 with the path intact.
  - No `.tmp` file is left in any case.

**Files:** modify `app/core/config.py`. Test: `tests/unit/test_config_claude.py`.

**Interfaces:**
- Produces: `Configuration._defaults() -> dict` (module-level function or staticmethod). It returns every section and key with the values `restore_to_original` uses today, plus `startup.first_start = True` and the `build` block. `library.path` is computed when the function is called. The public API is unchanged: `reset_config()`, `restore_to_original()` and every property keep their names.

- [ ] **Step 1: Write the failing tests**
  - `test_empty_config_is_replaced_with_defaults`: write `""` to `config.toml`. Then `Configuration(path).first_start is True`, `library_path == str(Path.home() / "Music")`, and a second `Configuration(path)` loads without error.
  - `test_partial_config_keeps_values_and_fills_missing_keys`: write `[startup]\nfirst_start = false\n[library]\npath = "<tmp.as_posix()>"\n`. Then `first_start is False`, `library_path == tmp.as_posix()`, `volume == 100` and `theme == "textual-dark"`, and the reloaded file has a `[playback]` section.
  - `test_corrupt_config_is_backed_up_and_replaced`: write `"[startup\nfirst_start = tru"`. Then exactly one `config.toml.bad-*` file exists next to it, holding the original bytes, and `first_start is True`.
  - `test_failed_save_keeps_the_previous_file`: monkeypatch `app.core.config.dump` to write half the data and then raise `OSError`. Setting `cf.volume = 50` raises. The file on disk still loads with `volume == 100`.
  - `test_reset_config_saves_once`: wrap `Configuration.save` with a counter. After `cf.reset_config()` the count is `1`.
- [ ] **Step 2:** run `python -m pytest tests/unit/test_config_claude.py -q -p no:cacheprovider`. The 5 new tests fail. The current ones pass.
- [ ] **Step 3: Implement**
  - `__init__`: if the file is missing, write `_defaults()`. Otherwise `load()` it. On `TomlDecodeError`, rename the file to `config.toml.bad-YYYYMMDD-HHMMSS`, log a warning and write `_defaults()`. Then deep-merge missing sections and keys from `_defaults()` (values already in the file win), and save once if anything was added. Treat an empty file the same as a missing one.
  - `save()`: dump to `<config_path>.tmp` in the same folder, then `os.replace` it over `config_path`.
  - `reset_config()` / `restore_to_original()`: assign into `self._data` directly, then call `save()` once. Leave the `build` block alone.
- [ ] **Step 4:** the same command passes, and so does `pytest --cov=app`.
- [ ] **Step 5:** commit `Recover from a missing, partial or corrupt config.toml (first-setup plan M1)`.

**Done when:** the three probe files from the audit (empty, partial, corrupt) each start the real app into the wizard (`drive.py --first-start` after overwriting `config.toml`). The corrupt one leaves a `.bad-*` backup.

### M2: The wizard ends when setup ends (S1)

**Status:** done on 2026-12-29 on branch `first-setup-m2`. Where it differs from the steps below:
- Textual never sets `is_mounted` back to False when it removes a screen, so the test asserts `is_attached` and `is_running` are both False instead. Before the fix both were True.
- `TestAppStartDispatch` in `test_orchestrator_claude.py` now builds a real `FirstSetupScreen`, so an autouse fixture replaces `SetupAudioPlayback` there.
- Verified with `drive.py --first-start` through all 7 pages: `setup audio stopped` is logged 0.5 s after `AppRestart`, while the main screen stays open 3 s more.

**Files:** modify `main.py` (`SCREENS`), `app/core/orchestrator.py` (`AppStart` branch). Tests: `tests/integration/test_app_startup_claude.py`, `tests/integration/test_orchestrator_claude.py`.

**Interfaces:**
- Produces: the wizard is no longer an installed screen. Every entry into setup pushes a **new** `FirstSetupScreen()` instance. M5 relies on this.

- [ ] **Step 1: Write the failing test** `test_finishing_setup_unmounts_the_wizard_and_stops_its_audio` (real app, `make_real_app(first_start=True)`). Monkeypatch `app.ui.first_setup.SetupAudioPlayback` with a fake that counts `teardown()`. Post `AppRestart`. Assert that the old wizard's `is_mounted is False`, `teardown` ran once, and no `FirstSetupScreen` is left in `app.screen_stack`.
- [ ] **Step 2:** run it. It fails with `is_mounted True` and `teardown` called 0 times.
- [ ] **Step 3: Implement.** Delete `"first-setup"` from `TUIMusic.SCREENS`. In the `AppStart` branch, push `FirstSetupScreen()`, imported inside the branch so `app/core` does not import `app/ui` at module load. `switch_screen("main")` then removes the uninstalled wizard, and its `on_unmount` runs.
- [ ] **Step 4:** in `test_orchestrator_claude.py`, change the assertion `("push_screen", "first-setup")` to check that the pushed object is a `FirstSetupScreen` instance. Run all three startup/orchestrator/first-setup test files; they pass.
- [ ] **Step 5:** commit `Remove the setup wizard when setup finishes (first-setup plan M2)`.

**Done when:** a `drive.py --first-start` run that finishes setup logs `setup audio stopped` in `tuimusic.log`. Add that `logger.info` to `teardown`, since a verify run cannot hear audio.

### M3: A scanning page you can trust (S4, S6, S7, S10; old R11)

**Status:** done on 2026-12-29 on branch `first-setup-m2`. Where it differs from the steps below:
- The spinner also runs while the folder is counted, as "Done when" asks, so the test is `test_spinner_timer_runs_only_while_busy`: no timer before the page is shown, while waiting for **Start scanning**, or after the import.
- `count_library()` counts the albums and artists that songs link to, not every row of those tables, so leftover rows are not counted.
- A count that fails shows `Could not read <path>: <error>` and counts again the next time the page is shown. Paths and errors are escaped before they go into markup.
- The four older tests that relied on scanning at mount, or on an empty folder blocking **Next**, now wait for the count or put a song in the folder.
- Verified with `drive.py --first-start`: an empty folder finishes into an empty main screen with the note on the last page, and counting `C:\` keeps the spinner moving (3 different frames in 3 snapshots) while **Previous** and **Next** still work.
- Left for M4: going back after an import and picking an empty folder keeps the songs from the first folder. (M4 now says so on the page.)

**Files:** modify `app/ui/first_setup.py` (`LibraryScanningPage`, `LibrarySelectionPage`, `StatsCard`, `SpinnerWithText`) and `app/core/database.py` (`scan_library`, new `count_library`). Tests: `tests/integration/test_first_setup_claude.py`, `tests/integration/test_database_claude.py`.

**Interfaces:**
- Produces: `Database.scan_library(library_path: str) -> int`, now a **plain blocking `def`**. Update the three `await db.scan_library` tests in `test_database_claude.py`.
- Produces: `Database.count_library() -> tuple[int, int, int]`, the number of songs, albums and artists, with one `SELECT COUNT(*)` per table. M4 uses the song count.
- Produces: `LibraryScanningPage._scanned_path: str | None` replaces the `path_changed` reactive. `LibrarySelectionPage` no longer reaches into `LibraryScanningPage`.

- [ ] **Step 1: Write the failing tests**
  - `test_scan_waits_until_the_page_is_shown`: a fake `scan_library` records calls. After mount, `calls == []`. After reaching page 6, `calls == [cf.library_path]`.
  - `test_count_for_latest_path_wins`: the fake sleeps 0.5 s for folder A and returns at once for folder B. Show page 6 on A, go back, submit B, show page 6 again, then wait 0.7 s. `#file-counter` shows B's count.
  - `test_import_error_is_shown_and_controls_come_back`: `app.library.import_library` raises `sqlite3.OperationalError("database is locked")`. The app is still running, `#title` contains `Import failed`, `#start-scan` and `#prev_button` are enabled, and `importing is False`.
  - `test_empty_folder_lets_you_continue_without_importing`: an empty temp folder gives `#start-scan.disabled is True`, `#title` containing `No music found` and `.mp3, .flac, .aac and .wav`, and `#next_button.disabled is False`.
  - `test_stats_card_shows_counts_after_import`: import the 2-song seed folder. The stats card reads `Songs: 2`, and `#title` reads `Imported 2 new songs.`
  - `test_unicode_and_long_paths_import` (Review Focus 5): a `Música/日本語/` folder holding a WAV with a 200-character name imports 1 song.
  - `test_spinner_timer_runs_only_while_importing`: `SpinnerWithText._timer` is `None` before **Start scanning** and after the import finishes.
- [ ] **Step 2:** run the file. The new tests fail.
- [ ] **Step 3: Implement**
  - Scan on `on_show` when `cf.library_path != self._scanned_path`. Run it with `run_worker(partial(self.app.db.scan_library, path), thread=True, exclusive=True, group="scan")`. Apply the result through `call_from_thread` only if `path == self.app.cf.library_path` at that moment. Showing the page with a new path sets `is_complete = False`.
  - Start the import worker with `exit_on_error=False`. Handle `Worker.StateChanged` with `WorkerState.ERROR`: log the exception, show `Import failed: <message>` in `#title`, set `importing = False`, re-enable **Start scanning**, and call `screen.refresh_nav()`.
  - A total of 0 shows the "No music found in <path>. TUIMusic reads .mp3, .flac, .aac and .wav files." message, keeps **Start scanning** disabled, and sets `is_complete = True` (D3). `SetupFinishedPage` says "Your library is empty. Import music later from Settings." when `count_library()[0] == 0`.
  - `_finish` fills the `StatsCard` from `count_library()` and shows `Imported 1 new song.` or `Imported {n} new songs.`
  - `SpinnerWithText` starts its timer in a `start()` method called from `start_scan`, and stops it in `stop()`, called on finish and on error.
- [ ] **Step 4:** run the file, `tests/integration/test_database_claude.py` and `tests/formal`; all pass.
- [ ] **Step 5:** commit `Make the setup scan and import page robust (first-setup plan M3)`.

**Done when:** a manual `--first-start` run on a drive root keeps the spinner moving while it counts, and a run with an empty folder can be finished.

### M4: Setup over an existing library (S3; D2)

**Status:** done on 2026-12-29 on branch `first-setup-m2`. Where it differs from the steps below:
- The count of songs is read when the scanning page mounts, which is when the wizard opens. A note above the choice reads "Your library already has N songs."
- The choice is disabled while an import runs (`test_choice_is_locked_while_importing`).
- An empty folder no longer hides songs that stay in the library: the page adds "Your library keeps its N songs." Nothing is purged without **Start scanning**.
- `test_interrupted_import_commits_nothing` passed before the change. It pins the single transaction in `import_library`, since `KeyboardInterrupt` skips the per-file `except Exception`.
- `test_keep_adds_only_new_files` also passed before the change, since import already skipped known paths. Keep is now a choice.
- With Keep selected over an earlier library, a second import in the same wizard adds to the first instead of replacing it. Select Replace to start over.
- Verified with `drive.py`: imported the 3 seed songs, quit on page 7, relaunched with `--reuse`, chose Replace with a 2-song folder B and finished. `MainScreen` and `db.json` hold only B's 2 songs, and `first_start = false`.

**Files:** modify `app/ui/first_setup.py` (`LibraryScanningPage`). Tests: `tests/integration/test_first_setup_claude.py`, `tests/integration/test_database_claude.py`.

**Interfaces:**
- Consumes: `Database.count_library()` (M3) and `self.app.library.purge_library()` / `import_library()` (Phase 4).
- Produces: a `RadioSet#existing-library` with `RadioButton#keep-library` ("Keep them and add new files", selected) and `RadioButton#replace-library` ("Replace them with this folder"). It is shown only when the DB held songs when the wizard opened. This replaces the `_imported` flag: purge before an import iff **Replace** is selected, or the DB was empty at open and this wizard has already imported (today's re-import behaviour).

- [ ] **Step 1: Write the failing tests**
  - `test_existing_library_offers_keep_or_replace`: seed the DB with 1 song and open the wizard. Page 6 shows `already has 1 song`, `#existing-library` is visible, and `#keep-library` is selected.
  - `test_replace_leaves_only_the_new_folder`: seed a song from folder A, select Replace, and import folder B. The DB holds only B's songs.
  - `test_keep_adds_only_new_files`: seed song `a.wav` and import a folder holding `a.wav` and `b.wav` with Keep selected. The DB holds 2 songs, and `#title` reads `Imported 1 new song.`
  - `test_empty_library_hides_the_choice`: `#existing-library.display is False`.
  - `test_interrupted_import_commits_nothing` (Review Focus 1, in `test_database_claude.py`): monkeypatch `Database._insert_song` to raise `KeyboardInterrupt` on the 2nd file. `import_library` raises, and `get_all_songs() == []`.
- [ ] **Step 2:** run them. They fail.
- [ ] **Step 3:** implement the `RadioSet` and the purge rule above. Read the song count once, when the screen opens.
- [ ] **Step 4:** they pass, and `test_going_back_and_reimporting_replaces_the_library` still passes.
- [ ] **Step 5:** commit `Ask before mixing setup's import with an existing library (first-setup plan M4)`.

**Done when:** in the real app, import folder A, quit on page 7, relaunch, choose Replace with folder B, and finish. `MainScreen` shows only B.

### M5: Reset asks first, then goes straight into setup (S5; D6)

**Status:** done on 2026-12-29 on branch `first-setup-m5`. Where it differs from the steps below:
- Reset did not leave the user on `MainScreen`, as S5 says. It also called `action_quit`, so the app closed 2.5 s later. It no longer quits.
- `MainScreen` is replaced, not kept. The `AppReset` branch switches to the wizard, which takes the old one off the stack. It then uninstalls `"main"`, so the switch removes the old screen, and installs a new `MainScreen()` that setup finishes into. A kept one shows the old values: after setup picked another folder, Settings still showed the old path in `#library_path`, and **Import** reads that box and saves it back to `cf.library_path`. The now-playing bar also kept the purged song. `test_finishing_after_reset_shows_the_new_import` failed this way with the design in step 3. So `test_confirmed_reset_opens_a_fresh_wizard` checks that the old `MainScreen` is removed (`is_attached` and `is_running` both False) instead of counting its rows.
- The branch also stops the old screen's play counter first, as **Purge** does, since song ids restart. It clears Discord presence (`rp.stop()`) and applies the reset `rich_presence` (off) straight away, like the theme. The theme comes from `cf.theme` (`textual-dark` after the reset), not a second copy of the default.
- `ResetModal`: Escape also cancels. "Reset TUIMusic?" is its title, with the rest of the approved text below it. Its style is in `quit_modal.tcss`, so `CSS_PATH` is unchanged.
- The cancel test checks that no `AppReset` was posted, because the Settings harness has no orchestrator to call `fake_library.reset`. `test_reset_posts_app_reset_and_awaits_action_quit` became `test_confirmed_reset_posts_app_reset_and_does_not_quit`. Also new: `test_escape_cancels_the_reset`, and an order test in `TestAppResetDispatch`.
- After a reset the scanning page offers no Keep/Replace, because the purge runs before the wizard counts the library (M4).
- Verified with `drive.py` (`m5-cancel`, `m5-reset-c`):
  - Cancel, Enter on the focused **Cancel**, and Escape each close the modal. `config.toml` keeps the seed values (volume 50, `first_start = false`) and the 3 songs stay.
  - With a song playing, Reset → Cancel keeps it playing. Reset → confirm logs `Stopping playback` and opens `Setup - 1 of 7` with the default `~/Music` path. The typed seed folder imports (`Imported 3 new songs.`), and finishing opens `MainScreen` with 3 rows, an empty now-playing bar and the new folder in Settings. `setup audio stopped` is logged 0.4 s after `AppRestart`.
  - A `--reuse` relaunch opens `MainScreen` with 3 rows, no wizard, and the default volume 100.

**Files:** modify `app/ui/pages/settings.py` (`reset`), `app/ui/modals.py` (new `ResetModal`) and `app/core/orchestrator.py` (`AppReset` branch). Style: extend `app/ui/styles/modals/quit_modal.tcss`, or add `reset_modal.tcss` to `CSS_PATH`. Tests: `tests/integration/test_settings_view_claude.py`, `tests/integration/test_app_startup_claude.py`.

**Interfaces:**
- Consumes: M2's "push a new `FirstSetupScreen()`", and `self.app.library.reset()` (Phase 4).
- Produces: `ResetModal(ModalScreen[bool])`. It returns `True` only from `#confirm-reset`, and **Cancel** has focus first. Its text: "Reset TUIMusic? This deletes every song, playlist and play count from the library and restores the default settings. Your music files are not touched."

- [ ] **Step 1: Write the failing tests**
  - `test_reset_asks_first_and_cancel_keeps_everything` (Settings harness): click `#reset-button`. A `ResetModal` is on screen. Clicking Cancel means `fake_library.reset` was not called.
  - `test_confirmed_reset_opens_a_fresh_wizard` (real app with 1 song, playing on the fake `ap`): confirm. `app.screen` is a new `FirstSetupScreen` on `Setup - 1 of 7`, `ap.stop` was called, `cf.first_start is True`, `app.theme == "textual-dark"`, and the suspended `MainScreen`'s `#songs_view` has 0 rows.
  - `test_finishing_after_reset_shows_the_new_import`: continue that run. Import the seed folder and post `AppRestart`. Exactly one `MainScreen` is in `app.screen_stack`, and `#songs_view` shows the new import.
- [ ] **Step 2:** run them. They fail.
- [ ] **Step 3: Implement.** Settings pushes `ResetModal` and posts `AppReset` only on `True`. The `AppReset` branch runs `ap.stop()`, then `library.reset()`, sets `app.theme = "textual-dark"`, then `switch_screen(FirstSetupScreen())`. `MainScreen` stays installed and mounted (see the S1 evidence), so the `DatabaseUpdate("all")` from the purge and the later import refresh it, and `AppRestart`'s `switch_screen("main")` shows it.
- [ ] **Step 4:** they pass.
- [ ] **Step 5:** commit `Confirm Reset and run setup straight away (first-setup plan M5)`.

**Done when:** a real-app run goes Settings → Reset → Cancel (nothing changes), then Reset → confirm → wizard → finish, and ends on `MainScreen` with the new import and no setup music.

### M6: Finish the pages (S8, S9, S11; D4, D5)

**Status:** done on 2026-12-29 on branch `first-setup-m6`. Where it differs from the steps below:
- `PlaybackOptions` holds the two startup switches as well as the playback controls, so Settings now has one **Playback** section in the old Playback slot, between Library and Online (the order the wizard uses). The separate "Startup behaviour" section is gone. Both widgets read `cf` when they are composed, instead of in Settings' `on_mount`. Their style is the new `components/options.tcss`, in `CSS_PATH`.
- The gating was already done by `8df7023` ("Respect the Rich Presence and LRCLIB switches"), so `songs.py`, `song_table.py` and `app/ui/main.py` are unchanged. `songs.py` checks `cf.lrc` before `LRC.get_lyrics`. `RichPresence` starts from `cf.rich_presence` at launch, sends nothing while it is off, and the switch (now the same widget in Settings and setup) calls `set_enabled`. Last.fm has no call site in `app/`, so its switch only saves `last_fm`.
- `play_song` still calls `rp.update` with presence off, so that turning presence on mid-song shows the song (an older test pins this). So `test_presence_is_not_updated_when_rich_presence_is_off` checks instead that a `RichPresence` built from the setting, with a fake in place of the Discord connection, never connects. The lyrics test already existed as `test_lyrics_off_sends_nothing_to_lrclib_and_says_so`, so it was not added twice. Both passed before the change.
- A step box holding only `-` or `+`, which an integer `Input` accepts, crashed the app with `ValueError` in Settings, and would have in setup too. The boxes now skip a value that is not a whole number (`test_a_sign_alone_in_a_step_box_is_not_saved`). Out-of-range values are still saved on every keystroke, as the older Settings tests pin.
- `/` could show a tip but never show it again after hiding it, because `_tip_displayed` meant both "shown once" and "shown now". The toggle now reads the card's `display`, and showing or hiding a tip cancels its delayed first display. `escape` is left out of the footer, since `/` already toggles.
- The Online intro is now one short line. The old one wrapped onto a second line when the tip appeared 1.5 s after the page, which moved every switch down a row and could swallow a click.
- The test app `SetupApp` has autospec `ap` and `rp`, since the Rich Presence switch calls `rp.set_enabled`. Tests: 8 new, 5 in `test_first_setup_claude.py`, 2 in `test_settings_view_claude.py` and 1 in `test_songs_view_claude.py`.
- Verified with `drive.py --first-start` (run `m6-wizard`). With focus on **Next**, `/` showed the tip, `escape` hid it, and `/` showed and hid it again. The footer reads `/ Show/hide tip`. Page 4 showed the playback controls, and `remember` was turned off. On page 5 all three switches were off, and LRCLIB was turned on and off again. After the import and finish, `config.toml` had `remember = false`, `lrc = false` and `first_start = false`. A song played on `MainScreen`, the lyrics view said lyrics are off, and `tuimusic.log` had no `lrclib` line. The Settings tab showed the same controls, with no "Startup behaviour" section. In a control run (`m6-lrc-on`) that left LRCLIB on, playing a song logged `Starting new HTTPS connection (1): lrclib.net:443`.

**Files:** create `app/ui/components/options.py`. Modify `app/ui/pages/settings.py`, `app/ui/first_setup.py`, `app/ui/pages/songs.py` (lyrics gate), `app/ui/components/song_table.py` and `app/ui/main.py` (presence gate), and the Last.fm call site. Tests: `tests/integration/test_first_setup_claude.py`, `tests/integration/test_settings_view_claude.py`, `tests/integration/test_songs_view_claude.py`.

**Interfaces:**
- Produces: `PlaybackOptions(Vertical)` and `OnlineOptions(Vertical)`, extracted from Settings the way `ThemePicker` was. They keep the existing widget ids (`#remember`, `#resume`, `#shuffle_algorithm`, `#volume_interval`, `#rich_presence`, `#lrc`, `#last_fm`, …) and write `cf` on change. Settings and the wizard both compose them.

- [ ] **Step 1: Write the failing tests**
  - `test_playback_choices_are_saved`: on wizard page 4, toggling `#resume` flips `real_cf.resume`.
  - `test_online_switches_start_off_and_save`: on page 5 all three switches are off, and toggling `#lrc` sets `real_cf.lrc is True`.
  - `test_settings_still_saves_playback_and_online`: the existing Settings switch tests pass unchanged against the extracted widgets.
  - `test_lyrics_are_not_fetched_when_lrc_is_off` (songs view): with `cf.lrc = False`, selecting a song makes no `LRC.get_lyrics` call.
  - `test_presence_is_not_updated_when_rich_presence_is_off`: with `cf.rich_presence = False`, `play_song` makes no `fake_rp.update` call.
  - `test_escape_hides_the_tip` and `test_slash_toggles_the_tip_from_the_next_button`.
  - `test_tips_have_no_placeholder_text`: no tip contains `aircraft`, `weapon` or `wingmen`.
- [ ] **Step 2:** run them. They fail.
- [ ] **Step 3: Implement**
  - Extract the two option widgets, then use them on wizard pages 4 and 5. Delete the album-art sentence from the Online page.
  - Gate `LRC.get_lyrics`, every `rp.*` call and the Last.fm calls on their `cf` flags at the call site.
  - Delete `TipCard.BINDINGS` and `action_dismiss`. Move the tip bindings to `FirstSetupScreen`: `slash` with `key_display="/"` and `escape`, each calling the current page's `action_toggle_tip` / `_hide_tip`.
  - Tip copy (D5 draft, the owner approves):
    1. Welcome: "Press [yellow]/[/yellow] to show or hide these tips, and [yellow]m[/yellow] to mute the music."
    2. Appearance: "The theme changes straight away. You can change it later in [yellow]Settings[/yellow]."
    3. Library: "Pick the folder that holds your music. Subfolders are included. TUIMusic reads [yellow].mp3, .flac, .aac and .wav[/yellow] files and never changes them."
    4. Playback: "These are only defaults. You can change every one later in [yellow]Settings[/yellow]."
    5. Online: "Each service stays off until you turn it on, and needs an Internet connection."
    6. Scanning: "Importing reads the tags of each file. Your files are not moved or changed."
    7. Finished: "Press [yellow]ctrl+p[/yellow] to open the command palette."
- [ ] **Step 4:** they pass, and so does the rest of the suite.
- [ ] **Step 5:** commit `Add playback and online choices to setup and honour them (first-setup plan M6)`.

**Done when:** a real-app run turns LRCLIB off in the wizard, plays a song, and the log shows no LRCLIB request.

### M7: Clean up, verify end to end, record (S12–S14)

**Status (cleanup part):** Steps 2 and 3 done on `first-setup-m7`. Removed from `file.py`: the `left`/`right` drive bindings, their empty actions, the `check_action` and `refresh_bindings()` call that only served them, and the unused `Iterable`, `Option` and `platform.system` imports. Removed from `SetupAudioPlayback`: `SFX_TIP`, `sfx_tip`, `SFX_NAVIGATE`, `sfx_navigate` and the write-only `_bgm_volume`. `sfx_navigate.wav` stays in `app/assets/setup/`, now unreferenced, for the owner to wire up or delete. The commented-out `on_show` and the idle spinner timer were already done in M3. `LoadingScreen` posts `AppStart` from `on_mount`, so the screen is on the stack when `AppStart`'s `pop_screen()` runs. `ExitingScreen` posts `AppExit` after one paint, not at once. Posting at once is a race: in a probe of Settings' Reset, which posts `AppReset` and then quits, `AppExit` was sent about 13 dispatches before `AppReset` reached the app (the app still handled the reset first, 10 of 10). After one paint it is sent about 80 dispatches after. M5 removes that quit. In `drive.py` runs, launch to `MainScreen` went from 2.68–2.81 s to 0.55–0.69 s, launch to the wizard from 2.64 s to 0.35 s, and `ctrl+q` to exit from 2.51–2.55 s to 0.13–0.21 s. New tests `test_startup_and_quit_have_no_fixed_wait` (both first screens) and `test_every_sound_resolves_from_any_working_directory` failed first. The suite has 363 passed, and `tests/formal` 5 passed. Real-app runs `m7-main-1` to `m7-main-3`, `m7-quit-playing` and `m7-setup` pass, including `backspace` and `escape` in the file browser. The verify skill lives in the gitignored `.claude/`, so its update is not in this commit: `drive.py` gets an `exited` step and a timed `<ready>`, and `SKILL.md` drops the 2.5 s gotcha and `screen:ExitingScreen`.

**Status (integration and verification):** done on 2026-12-29 on `first-setup-m2`, after merging `first-setup-m5` (`bdfaf45`), `first-setup-m7` (`c98252f`) and `first-setup-m6` (`f9a593b`). The only conflict was the imports in `settings.py`; both sides were kept.
- **Tests added.** `test_wizard_can_be_finished_with_keyboard_only` (step 1), and `test_reset_shows_default_choices_in_setup_and_setup_choices_in_settings`, which checks M5 and M6 together: after Reset the wizard shows the default options, and Settings then shows what setup chose. The keyboard test pauses 0.3 s between `enter` presses, because `Button` ignores `enter` during its 0.2 s active effect, as it does clicks.
- **80×24 (Review Focus 3) found two faults,** each fixed after a failing test. The Playback page cut off its two step boxes with no way to scroll to them, and **Start scanning** sat below the screen once the tip opened. Each page body now scrolls (`VerticalScroll`, kept out of the tab order), and the stats card stays hidden until an import, since before one it showed only `?`. Tests: `test_every_control_can_be_reached_at_80x24` and `test_start_scanning_is_in_view_at_80x24_without_scrolling`.
- **Cleanup.** Six unused imports removed from `first_setup.py`.
- **Real app** (`drive.py`, which now also takes `--size`):
  - `int-fresh2`: a fresh install with no `config.toml`, through all 7 pages, to `MainScreen` with 3 rows (41 steps).
  - `int-chain2` (83 steps): import, quit on the last page, relaunch, replace with a 2-song folder, play a song, Reset then cancel (the song keeps playing), Reset then confirm, setup again with every online switch off, and finish with 3 rows and nothing playing. No LRCLIB request and no error in the log.
  - `int-small3`: the whole wizard at 80×24, including the Keep/Replace choice.
- **Performance,** 3,000 WAVs, eight interleaved runs each against M4 (`e8e7efc`): import median 0.41 s (M4: 0.42 s); UI loop lag median 5.5 ms (6 ms), worst per run 9–28 ms (14–24 ms). Startup to the main screen 0.52–0.57 s (2.56 s), to setup 0.29–0.37 s (2.56 s); quit 0.09–0.15 s (2.53 s). Reset purges 3,000 songs in 14–17 ms, so it can stay on the UI thread.
- **Suite:** `pytest --cov=app` 380 passed (91% line coverage of `app`), and `tests/formal` 5 passed. The 80×24 test failed once under full-suite load before it waited for the scroll that follows focus; it passed 3 of 3 alone and in the final run.
- **Verify skill.** Its update (`drive.py`'s `exited` step, timed `<ready>` and `--size`; `SKILL.md`; `features/first-setup.md`) is in this worktree's gitignored `.claude/skills/`. It is not copied to the main checkout, which is on another branch where setup still behaves the old way.

**Files:** `app/ui/components/file.py`, `app/ui/first_setup.py`, `app/core/audio.py`, `app/ui/loading.py`, `app/ui/exiting.py`, `.claude/skills/verify-tui-music/features/first-setup.md`, `docs/KEYBOARD_SHORTCUTS.md`, `docs/CONFIGURATION.md`, `docs/INSTALLATION.md`, `docs/CHANGELOG.md`, `docs/ROADMAP.md` and `docs/DEFECT_REPORT_FIRST_SETUP.md`.

- [ ] **Step 1: Write the failing test** `test_wizard_can_be_finished_with_keyboard_only` (Review Focus 4). Use `tab`/`enter`/typing only, with no `click`, from page 1 to `MainScreen`, including Enter on the library path and **Start scanning**.
- [ ] **Step 2: Delete dead code.** Remove the `left`/`right` drive stubs and their empty actions, the commented-out `on_show`, and `sfx_tip`, `SFX_TIP`, `sfx_navigate` and `SFX_NAVIGATE`. Update `test_setup_audio_claude.py`.
- [ ] **Step 3:** remove `sleep(2.5)` from `LoadingScreen` and `ExitingScreen`. The existing startup tests stay green.
- [ ] **Step 4:** run `pytest --cov=app` and `tests/formal` (5 passed).
- [ ] **Step 5: Verify in the real app** with the `verify-tui-music` skill:
  - A fresh install from no `config.toml`, through all 7 pages, to `MainScreen` with 3 rows.
  - The M4 relaunch-and-replace journey.
  - The M5 Reset journey.
  - A snap of every page at `SIZE = (80, 24)` (Review Focus 3).
  - Update `features/first-setup.md`: drop the stale `bgm.mp3` gotcha, and record finish and reset as driven.
- [ ] **Step 6: Docs.**
  - `KEYBOARD_SHORTCUTS.md`: wizard `m`, `/`, `escape`; file browser `backspace`, `escape`.
  - `CONFIGURATION.md`: every key, its default, and the M1 recovery rules.
  - `INSTALLATION.md`: first launch, and data files living in the working folder (D1).
  - `CHANGELOG.md`: an Unreleased entry.
  - `ROADMAP.md`: mark "(UI) First setup section" done.
  - `DEFECT_REPORT_FIRST_SETUP.md`: mark the old open items (R5, R6, R8, R10–R12, I2–I3, I5–I9, I13–I16, A9, A10) as fixed here, and link this plan.
- [ ] **Step 7:** commit `Clean up and verify the first-setup flow end to end (first-setup plan M7)`.

**Done when:** every journey in step 5 passes with screenshots, and the suite is green.

---

## 7. Out of scope

- D1: moving data files to a per-user data directory.
- Adding formats to `SONG_EXTENSIONS` (`.m4a`, `.ogg`, `.opus`). Check first which formats `just_playback` can actually decode, including whether `.aac` plays today.
- ListenBrainz and MusicBrainz settings, and Last.fm sign-in or scrobbling.
- Localizing the wizard text with Babel.
