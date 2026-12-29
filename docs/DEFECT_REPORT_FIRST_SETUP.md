# Defect Report: First-Setup Flow

Date: 2026-12-19 (updated same day with fixes) · Branch: `first-setup` · Sources: `/ponytail-review` and `/ponytail-audit`, both scoped to the first-setup flow

Scope: `app/ui/first_setup.py`, `app/ui/components/file.py`, `app/core/config.py`, `app/core/orchestrator.py`, `SetupAudioPlayback` in `app/core/audio.py`, `Database.scan_library` / `import_library` / `add_song`, `app/ui/loading.py`, `app/ui/exiting.py`, `docs/ROADMAP.md`.

Assumed load: one person running the TUI on their own machine, with a local library of a few thousand files.

For whole-repo findings, see [DEFECT_REPORT.md](./DEFECT_REPORT.md). Refs below: **R** = review, **A** = audit, **I** = inconsistency, **N** = new finding after the first report. Section 5 holds the fix plans for A6–A8.

---

## 1. Summary

**Overall (as found; A1–A4 since fixed, see the fix log below):** The wizard cannot be reached on a fresh install. Missing `config.toml` crashes `Configuration` before any screen shows (A1). On Linux and macOS, the app does not even import (A2). When the wizard does run, the library page has two bugs. A typed path is never saved (R1). "Select folder" can save the wrong folder (R2). Three of the seven pages (Appearance, Playback, Online) are text only and write no settings (I4–I6). One odd filename in the library crashes the import (A3). The finish button says "Restart" but quits the app (A7). Settings → Reset, the other way into the wizard, crashes (A4).

The navigation logic itself (page gating in `check_action`, file browser show/hide) works as designed. No test drives `FirstSetupScreen` itself (R8).

### Fix log (2026-12-19)

A1–A4 are fixed, so a new user can now reach the wizard on Windows, Linux and macOS, and Settings → Reset works. Nothing is committed yet.

| Ref | Fix | Files |
|---|---|---|
| A1 | `_create_config` builds empty sections plus a `build` block, then calls `reset_config()`, which fills and saves every default | `app/core/config.py` |
| A2 | `os.listdrives()` only if it exists, else `["/"]`; `drive_idx` defaults to `0` | `app/ui/components/file.py` |
| A3 | One `Database._is_song()` check (`splitext`, lowercased) replaces the three `split(".")[1]` copies. `Song.from_file` lowercases the extension, catches `MutagenError` (keeps the filename fallback) and reads the year from the first 4 digits of a FLAC `DATE` | `app/core/database.py`, `app/core/models.py` |
| A4 | `purge_library(lambda: None)` in the `AppReset` branch | `app/core/orchestrator.py` |
| N1 | `check_action` became `can_leave(forward)`, one rule for both directions. `refresh_nav()` disables `#prev_button` / `#next_button` from it, and runs on every page change and wherever pages called `refresh_bindings()`. The button handlers also check `can_leave`. This also resolves review finding 9 (near-copy branches) | `app/ui/first_setup.py`, new `tests/integration/test_first_setup_claude.py` |
| R3 | A second import in the wizard purges the library first, on the worker thread, so going back and picking another folder replaces the first import instead of adding to it. Changing the path also resets the scanning page's `is_complete`, so **Next** stays off until the new folder is imported | `app/ui/first_setup.py`, `tests/integration/test_first_setup_claude.py` |
| R4 | `can_leave` blocks going back from the scanning page only while an import runs (`LibraryScanningPage.importing`). **Next** still needs a finished import | `app/ui/first_setup.py`, same test file |
| R7 | "Start scanning" is composed `disabled=True` and is disabled again while a new count runs; `_refresh_scan` enables it. `_total_files` defaults to `0` | `app/ui/first_setup.py`, same test file |
| A5 | Asset paths are built from `Path(__file__)`, so BGM and sound effects load from any working directory. BGM starts at `BGM_VOLUME = 0.1`. `m` calls the new `toggle_bgm_mute()`. `teardown` stops `_sfx` instead of `_bgm` a second time. `SFX_TIP` gets its missing `.wav` | `app/core/audio.py`, `app/ui/first_setup.py`, new `tests/unit/test_setup_audio_claude.py`, verify `SKILL.md` gotcha |
| A6 | `import_library` is a plain blocking `def` that uses one connection and one transaction. The new `_insert_song(cursor, song)` is shared with `add_song`. It skips files already in the DB, counts only added songs, and logs and skips a file that fails to insert. The wizard and Settings run it with `run_worker(partial(...), thread=True, exclusive=True)`. The wizard's callbacks only store the path and count, a 0.1 s `set_interval` shows them, and the finish callback uses `call_from_thread` | `app/core/database.py`, `app/ui/first_setup.py`, `app/ui/pages/settings.py`, tests in `test_database_claude.py`, `test_settings_view_claude.py`, `tests/formal/test_library_sync.py`, verify `drive.py` |
| A7 | The `AppRestart` branch sets `first_start = False` and calls `switch_screen("main")` instead of quitting; the dead second `AppRestart` block is gone. The finish button reads "Start using TUIMusic" | `app/core/orchestrator.py`, `app/ui/first_setup.py`, `tests/integration/test_orchestrator_claude.py`, `tests/integration/test_app_startup_claude.py`, verify recipe `features/first-setup.md` |
| A8 | Deleted the `get_default_screen()` override, so the default screen is Textual's blank `Screen` and `MainScreen` is built once, by `push_screen("main")`. `MessageOrchestrator` refreshes through `self.app.get_screen("main")`, the screen the user sees | `main.py`, `app/core/orchestrator.py`, `tests/integration/test_orchestrator_claude.py` (fake `get_screen`), new `tests/integration/test_app_startup_claude.py` |
| R1 | On Enter, a valid typed path is saved to `cf.library_path` and the scanning page recounts it (`path_changed = True`), as **Select folder** already did. A new `Input.Changed` handler keeps **Next** off while the box differs from the saved path, so an edit only counts once submitted | `app/ui/first_setup.py`, `tests/integration/test_first_setup_claude.py` |
| R2 | New `FileBrowser._target()`: the highlighted subfolder, else the folder being viewed. Both the "Folder:" label and **Select folder** use it, so `..` or a highlighted file now picks the current folder. `PathValidator` requires an existing directory, and rejects `""`, which used to mean the cwd | `app/ui/components/file.py`, `app/core/textual/validators.py`, new `tests/integration/test_file_browser_claude.py`, `tests/unit/test_validators_claude.py` |
| N2 | `FileBrowser._refresh` also catches `FileNotFoundError` and shows a disabled "Folder not found." row. The existing "Permission denied." row is disabled too: both are plain `ListItem`s without `.path`, so highlighting them used to raise `AttributeError`. `FoldersPage` ignores a `FileSelected` whose path is not a file: `DirectoryTree` reports a missing root that way, and `populate()` crashed on it while the hidden default `MainScreen` was still on the loading screen | `app/ui/components/file.py`, `app/ui/pages/folders.py`, tests in `test_first_setup_claude.py` and `test_folders_view_claude.py` |
| I4 | `ThemePreview` became `ThemePicker`, used by Settings and the Appearance page. It has Dark/Light radio buttons, a theme dropdown built from `app.available_themes`, and a 3-row `DataTable` preview. Picking a theme sets `app.theme` live and saves `cf.theme`/`cf.color_scheme`. The saved theme is applied at startup when it is a known theme. The hand-written `THEMES` list (4 misspelled `cappuccin-*` names) is deleted | `app/ui/components/theme.py`, `app/ui/styles/components/theme.tcss`, `app/ui/pages/settings.py`, `app/ui/first_setup.py`, `main.py` |

Tests: the strict xfails and `pytest.raises` checks that pinned A1, A3 and A4 now assert the fixed behaviour. Four formal-suite findings were fixed too (mixed-case extensions, dotted names, files with no extension, corrupt FLAC). Fixing the `conftest.py` TOML bug (`DEFECT_REPORT.md` R1) unblocked 70 more tests. It also showed a Folders-page crash on Linux (`st_birthtime`), which is now fixed in `app/ui/pages/folders.py`.

Full suite (`tests/unit`, `tests/integration`, `tests/formal`): **241 passed, 1 xfailed, 0 failed, 0 errors**. The one xfail is an unrelated playlist-duration bug.

ThemePicker was driven in the real app (wizard Appearance page): switching to Light and picking "Textual Light" changed the background from `#121212` to `#e0e0e0` straight away, saved `color_scheme = 1` and `theme = "textual-light"`, and survived a relaunch. Settings → theme was covered by Pilot tests only: the picker is below the fold there, and `drive.py` has no scroll step.

**Dropped (owner's decision, 2026-12-19):** I10, drive switching with the arrow keys. Page navigation now uses fixed **Previous** and **Next** buttons in a `#navigation-bar`, and the `left`/`right` page bindings are gone. That change brought one regression, N1, which is now fixed. In a `drive.py --first-start` run, **Next** stayed on page 6 until "Start scanning" had imported 3 of 3 files, then moved to page 7.

Still not verified: the rest of the wizard run in the real app, and Linux/macOS at runtime. A2 was checked by deleting `os.listdrives` in a script.

### Fix log (2026-12-29)

Every item still open above is fixed by the milestones of [FIRST_SETUP_PLAN.md](FIRST_SETUP_PLAN.md), on branch `first-setup-m2`. The plan has the details and the evidence.

| Ref | Fixed by | How |
|---|---|---|
| A9 | M1 | `config.toml` is saved to a temporary file and swapped in, so a crash mid-save cannot truncate it. A missing, partial or corrupt file is repaired at startup. |
| A10, I9 | M7 | The unused `sfx_tip`/`sfx_navigate` hooks are deleted. The wizard plays only the sounds whose files exist (background music, confirm and back). |
| R5 | M6 | The tip keys moved to `FirstSetupScreen`: `/` toggles and `escape` hides, wherever focus is. In a text box `/` types a slash instead. |
| R6, R10, R12 | M3, M7 | No debug toasts or commented-out code remain; the file browser's empty `left`/`right` drive stubs are deleted. |
| R8 | M2–M7 | `test_first_setup_claude.py` drives `FirstSetupScreen` page by page, and `test_app_startup_claude.py` drives the real app through setup, including keyboard only. |
| R11 | M3 | The spinner's timer runs only while counting or importing. |
| I2, I6 | M6 | The Online page offers the three services that have a setting, through the same switches as Settings, and no longer promises album art. The switches are respected (see `DEFECT_REPORT.md` A4). last.fm has no feature yet. |
| I3 | M7 | The fixed 2.5 s sleeps in the loading and exiting screens are gone. |
| I5 | M6 | The Playback page has the same controls as Settings. |
| I7 | M6 | The seven tips describe TUIMusic. |
| I8 | M3 | The stats card shows the songs, albums and artists imported. |
| I13 | M2–M7 | The verify skill has driven scan, finish, reset and replace. |
| I14, I15 | M7 | `CONFIGURATION.md`, `INSTALLATION.md` and `KEYBOARD_SHORTCUTS.md` are written. |
| I16 | M7 | `CHANGELOG.md` "Unreleased" lists the first-setup work. |

### Recommended fix order

| # | Fix | Effort | Ref | Status |
|---|---|---|---|---|
| 1 | Create a full default config (all sections, incl. `build`) when `config.toml` is missing; flip the strict xfail | small | A1 | ✅ fixed |
| 2 | Guard `os.listdrives` (Windows-only); default `drive_idx = 0` | 2 lines | A2 | ✅ fixed |
| 3 | Save the typed path on `Input.Submitted` and set `path_changed = True` | 2 lines | R1 | ✅ fixed |
| 4 | Fix "Select folder": use the highlighted dir, else the current folder; make `PathValidator` require a directory | small | R2 | ✅ fixed |
| 5 | Parse extensions with `Path(file).suffix`; catch per-file errors during import | small | A3 | ✅ fixed |
| 6 | Pass a no-op callback to `purge_library()` in the `AppReset` branch; update the test that pins the crash | 1 line | A4 | ✅ fixed |
| 7 | Finish: switch to `MainScreen` instead of quitting; build `MainScreen` only once (plans in section 5) | small | A7, A8 | ✅ fixed |
| 8 | Fix BGM path and start volume; make `m` a toggle; fix `teardown` | small | A5 | ✅ fixed |
| 9 | Allow going back from the scanning page while no import runs; disable "Start scanning" until the count is ready | small | R4, R7 | ✅ fixed |
| 10 | Remove debug toasts, dead stubs and commented code. With I10 dropped, the drive-switch stubs (R10) have no planned use and can go | small | R6, R10, R12 | ✅ fixed (M7) |
| 11 | Add one Pilot test for the library page and page gating | small | R8 | ✅ fixed |
| 12 | Build the Playback / Online controls; replace placeholder tips | medium | I2, I5–I7 | ✅ fixed (M6; I4 earlier) |
| 13 | Restore page gating on the Previous/Next buttons | small | N1 | ✅ fixed |
| 15 | Survive a missing library folder (`FileBrowser`, `FoldersPage`) | small | N2 | ✅ fixed |
| 14 | One connection per import, run in a thread (plan in section 5) | medium | A6 | ✅ fixed |

### Troubleshooting notes

- **Fresh install (A1, fixed):** delete `config.toml` and run `python main.py`. The decisive line is `FileNotFoundError` from `open(config_path, "r+")` in `_create_config`. Changing the mode to `"w"` alone is not enough. `reset_config()` then writes into `self._data` before it exists, and no section dicts are created. To re-check: delete `config.toml` and start the app; it should open the wizard.
- **Linux/macOS (A2, fixed):** before the fix, `python -c "import app.ui.components.file"` gives `ImportError: cannot import name 'listdrives' from 'os'`.
- **Typed path ignored (R1):** type a valid folder, press Enter, advance to the scanning page. The file count is for the old `cf.library_path`, and `config.toml` is unchanged.
- **BGM silent (A5):** run from the repo root. `tuimusic.log` shows `no bgm file found, bgm will not play`. The file lives at `app/assets/setup/bgm.mp3`.
- **Verify skill:** `.claude/skills/verify-tui-music/features/first-setup.md` drives only open and navigate. Scan and finish are not yet driven. Re-run them now that A1–A4 are fixed, and again after fixes 3, 4 and 7.

---

## 2. Review (`/ponytail-review`)

**What this code does:** `FirstSetupScreen` is a 7-page wizard inside a `ContentSwitcher`, moved with left/right. The library page picks a folder by typing or with `FileBrowser`. The scanning page counts files, then imports them into SQLite. The finish page posts `AppRestart`.

### Must fix

1. **Typed library path is never saved** (`app/ui/first_setup.py:265-268`)
   - **Problem:** `check_path` only sets `is_complete`. It never writes `cf.library_path` or sets `path_changed`. Type `D:\Music`, press Enter, and the wizard scans and imports the old default `~/Music`.
   - **Fix:** On a valid submit, set `self.app.cf.library_path = event.value` and `self.screen.query_one(LibraryScanningPage).path_changed = True`, as `close_file_browser` already does.
   - **If skipped:** Users who type a path import the wrong folder, or nothing.
   - **Status:** ✅ Fixed as proposed. Also, **Next** is now off while a typed path has not been submitted; before, an unsaved edit could be carried past the page. In the real app, a typed folder blocked Next until Enter. Then `config.toml` held it, the scan page showed `0 / 1 files`, and the import added that folder's song. Note: in Textual's `Input`, `ctrl+a` moves to the start of the line; `ctrl+u` clears it.

2. **"Select folder" saves the wrong path** (`app/ui/components/file.py:143-149`, `app/core/textual/validators.py:5-9`)
   - **Problem:** It joins the current folder with the highlighted item's *name*. With `..` highlighted in `C:\Users\me\Music`, it saves `C:\Users\me\Music\me`, which does not exist. With a file highlighted, it saves the file. `PathValidator` also accepts files.
   - **Fix:** Use the highlighted item's `path` when it is a non-parent directory. Otherwise use `self.path`. In `PathValidator`, check `Path(value).is_dir()`.
   - **If skipped:** The scan finds 0 files, and the import "completes" with an empty library.
   - **Status:** ✅ Fixed as proposed. The tests cover `..`, a subfolder and a file. In the real app: **Select folder** with `..` highlighted saved `...\library`, and with `Albums` highlighted it saved `...\library\Albums`.

N1. **Previous/Next buttons skip the page checks** (`app/ui/first_setup.py:179-215`), added 2026-12-19
   - **Problem:** The new buttons call `action_prev_page` / `action_next_page` straight from `@on(Button.Pressed)`. `check_action` still gates `retreat_page` / `advance_page`, but those actions no longer exist, so it never runs. **Next** now leaves the library page with an invalid path, and leaves the scanning page before any import. The user can finish setup with an empty library.
   - **Fix:** Keep one rule, "can this page be left", and use it to set `#prev_button.disabled` / `#next_button.disabled` in `_update()` and wherever `refresh_bindings()` is called today. Rename the `check_action` cases to match, or delete `check_action` once the buttons use the rule.
   - **If skipped:** A new user can skip the import and land in an empty app.
   - **Status:** ✅ Fixed as proposed. A Pilot test walks every gate: invalid path, missing import, first and last page.

N2. **Wizard crashes when the library folder does not exist** (`app/ui/components/file.py:159-166`), found 2026-12-19 while testing N1
   - **Problem:** `LibrarySelectionPage` builds a hidden `FileBrowser` on `cf.library_path`, and its `on_mount` lists that folder. `_refresh` catches only `PermissionError`. If the folder is missing, `iterdir()` raises `FileNotFoundError` and the wizard crashes. The default path is `~/Music`, so a fresh install with no Music folder never gets past the wizard.
   - **Fix:** `except (PermissionError, FileNotFoundError):`. Better still, open the browser on the nearest existing parent folder.
   - **If skipped:** Users without `~/Music`, such as many Linux, server and WSL setups, cannot finish setup.
   - **Status:** ✅ Fixed. A second crash had the same cause. On any launch with a missing library path, the hidden default `MainScreen` builds `FoldersTree` on that path. `DirectoryTree` posts `FileSelected` for the missing root, and `FileDetails.populate()` raises `FileNotFoundError` while the loading screen is still up. `FoldersPage` now ignores selections that are not files. Driven in the real app: with the library folder deleted, the wizard opens, Next is disabled on the library page, and Browse lists `..` and "Folder not found.". A8 (one `MainScreen`) would hide this crash during the wizard, but a normal start would still hit it, so the guard stays.

### Should fix

3. **Re-import mixes two libraries** (`app/ui/first_setup.py:301-331`)
   - **Problem:** Import folder A, go back, pick B, import again. The DB now holds A and B. `import_cnt` also counts files that `add_song` skipped as duplicates.
   - **Status:** ✅ Fixed. A6 made `import_cnt` count only added songs. A second import in the wizard now purges first, but only when this page already imported, so a first import never deletes anything. The new test imports folder A, goes back, picks folder B and imports again; only B's song remains. Without the purge, the test fails with A's two songs still present. In the real app the same journey ended on `MainScreen` with only folder B's 1 song.
   - **Fix:** Purge before import in `start_scan`. Count only when `add_song` returns an id.
   - **If skipped:** The first library view shows songs from a folder the user rejected, until the next `update_library` deletes them.

4. **Cannot go back from the scanning page before importing** (`app/ui/first_setup.py:197-198`)
   - **Problem:** `retreat_page` is blocked until `is_complete`. A user who sees a wrong count must import the wrong folder before going back.
   - **Fix:** Block only while an import worker runs.
   - **If skipped:** A wrong large folder must be imported in full before it can be fixed.
   - **Status:** ✅ Fixed. **Previous** works on the scanning page until an import starts, and is off while it runs. Driven in the real app: Previous from page 6 went to page 5 before importing.

5. **Esc on the tip card never fires** (`app/ui/first_setup.py:34-48`)
   - **Problem:** `TipCard` binds `escape`, but neither it nor its child can take focus, so the binding is never reached. Its `action_dismiss` would also desync `Page._tip_displayed`.
   - **Fix:** Delete the `TipCard` binding and action. Bind `escape` on `Page` to `_hide_tip`.
   - **If skipped:** Only `/` closes tips. The footer shows the key as `?`, which Textual names `question_mark`, so that key does nothing.

6. **Debug toasts show on page 1** (`app/ui/first_setup.py:290, 311-317`)
   - **Problem:** `path_changed` defaults to `True`, and Textual runs its watcher on mount. Toasts saying "path selection changed" and "updated file count is N" pop up on the welcome page.
   - **Fix:** Delete both `notify` calls.
   - **If skipped:** First impression shows debug text.

7. **Start button can crash before the count is ready** (`app/ui/first_setup.py:288, 298, 326`)
   - **Problem:** "Start scanning" is enabled at compose. `_total_files` is set only after `_refresh_scan` finishes. On a slow disk or a large folder, a click before then raises `AttributeError` in `_update_progress`.
   - **Fix:** Compose the button with `disabled=True` and set `_total_files = 0` as a class default.
   - **If skipped:** Rare crash for impatient users with large libraries.
   - **Status:** ✅ Fixed as proposed. The button is also disabled while a changed path is recounted.

8. **No test for the wizard** (`tests/`)
   - **Problem:** Nothing tests `check_action` gating, path saving or the finish flow. R1 and R2 would have failed one Pilot test.
   - **Fix:** One `app.run_test()` test: type a path, press Enter, press right, assert `cf.library_path` and the page index.
   - **If skipped:** Regressions in the only entry path for new users go unseen.

### Nice to have

9. ✅ **Near-copy branches in `check_action`** (merged into `can_leave` with the N1 fix) (`app/ui/first_setup.py:186-211`): `retreat_page` and `advance_page` repeat the same page checks. Compute "page allows leaving" once, then add the bounds check. About -10 lines.
10. **Drive-switch stubs** (I10 dropped, so delete them) (`app/ui/components/file.py:57-58, 125-128, 132-135`): `left`/`right` bind to empty actions with swapped names (`left` = advance). Delete them until built. The `Select` already switches drives.
11. **Spinner redraws at 60 Hz all the time** (`app/ui/first_setup.py:59-62`): the timer starts on mount, while the page is hidden and idle. Start it in `start_scan` and stop it in `_finish`.
12. **Commented-out `on_show`** (`app/ui/first_setup.py:299-300`): delete.

Verdict: fix 1 and 2 first.
Lean: about -25 lines possible.
Not checked: focus behaviour when `ContentSwitcher` hides the focused `Page`. It was not driven.

---

## 3. Audit (`/ponytail-audit`)

**What this flow does:** On launch, `LoadingScreen` posts `AppStart`. `MessageOrchestrator` then pushes the wizard if `cf.first_start` is true. The wizard writes `config.toml` and imports the library into SQLite. Finishing sets `first_start = false` and quits. Settings → Reset sets `first_start = true` again.

### Must fix

1. **Fresh install crashes before the wizard** (`app/core/config.py:21-48`)
   - **Problem:** With no `config.toml`, `_create_config` opens the file with `"r+"`, which raises `FileNotFoundError`. With `"w"`, `reset_config()` still writes into `self._data` before it exists. No `startup`/`library`/…/`build` sections are ever created.
   - **Fix:** Keep one `DEFAULTS` dict with every section. If the file is missing, `dump(DEFAULTS)` and load it. Then remove the strict xfail in `tests/unit/test_config_claude.py:105`.
   - **If skipped:** No new user ever sees the wizard.
   - **Status:** ✅ Fixed. `_create_config` now builds every section, including `build`, then calls `reset_config()`. The strict xfail is removed.

2. **App does not start on Linux/macOS** (`app/ui/components/file.py:2, 77-81`)
   - **Problem:** `os.listdrives` exists only on Windows (Python 3.12+). The import fails, and `main.py` imports `first_setup.py`, which imports `file.py`. `drive_idx` is also left unset when no drive matches, for example a UNC path, which raises `AttributeError` in `compose`.
   - **Fix:** `self.drives = os.listdrives() if hasattr(os, "listdrives") else ["/"]`. Set the class default `drive_idx = 0`.
   - **If skipped:** `run_app.sh` users get an `ImportError`.
   - **Status:** ✅ Fixed as proposed. It was checked by deleting `os.listdrives` in a script, not on a real Linux or macOS machine.

3. **One odd filename crashes the import** (`app/core/database.py:33, 60`)
   - **Problem:** `file.split(".")[1]` raises `IndexError` on `README` (no dot). It reads ` Intro` for `01. Intro.mp3`, so that song is skipped. A corrupt tag makes `Song.from_file` raise. Any error kills the worker, which exits the app (`run_worker` defaults to `exit_on_error=True`).
   - **Fix:** `Path(file).suffix[1:].lower()`. Wrap `Song.from_file`/`add_song` per file in `try/except`, log the error and skip the file. See also `DEFECT_REPORT.md` A5/A6.
   - **If skipped:** A real-world library folder crashes the wizard mid-import.
   - **Status:** ✅ Fixed. There is one shared `Database._is_song()` check. Instead of a `try/except` per file, `Song.from_file` catches `MutagenError` and keeps the filename fallback, so a corrupt file is still listed. A FLAC `DATE` like `2018-01-01` reads as 2018. `update_library` got the same fix.

4. **Settings → Reset crashes** (`app/core/orchestrator.py:42-43`)
   - **Problem:** `purge_library()` is called without its required `finish_callback`, so it raises `TypeError`. The config is already reset, but the DB is not purged.
   - **Fix:** `self.app.db.purge_library(lambda: None)`. Update `tests/integration/test_orchestrator_claude.py:209-212`, which pins the crash.
   - **If skipped:** The second documented way into the wizard crashes the app.
   - **Status:** ✅ Fixed as proposed. The test now asserts that `purge_library` is called once.

### Should fix

5. **Background music never plays; `m` and `teardown` are wrong** (`app/core/audio.py:56, 77, 86-87`; `app/ui/first_setup.py:184-185`)
   - **Problem:** `BGM_TRACK` is `./assets/setup/bgm.mp3` relative to the working folder. The file is at `app/assets/setup/bgm.mp3`. If found, it starts at volume `0.0`, so `m` (set 0.0) changes nothing and there is no unmute. `teardown` stops `_bgm` inside the `_sfx` check, so sound effects never stop.
   - **Fix:** Build the path from `Path(__file__).parent.parent / "assets/setup"`. Start at a real volume. Make `m` toggle. Change line 87 to `self._sfx.stop()`.
   - **If skipped:** A shipped 1-file feature is silent and its key is a no-op.
   - **Status:** ✅ Fixed. Earlier uncommitted work had moved the paths to `app/assets/setup/...` and set volume `0.1`. Those paths only worked when the app ran from the repo root, and the `m` and `teardown` bugs were still there. Now: module-relative paths, `toggle_bgm_mute()`, and `teardown` stops `_sfx`. Unit tests use a fake `Playback`: assets resolve from a temp working directory, `m` toggles `0.1 → 0 → 0.1`, and teardown stops both players. A real `Playback` check gave the same toggle values and stopped both players. In a real-app wizard run, the log no longer says `no bgm file found`. `sfx_tip.wav` does not exist yet, so that effect only logs a warning.
   
6. **Import is slow and blocks the UI** (`app/core/database.py:56-69, 165-185, 485-489`)
   - **Problem:** Each file opens a new SQLite connection and commits its own transaction. The mutagen tag read runs on the UI event loop. At a few thousand files, that means thousands of disk syncs and a stuttering spinner.
   - **Fix:** Use one connection and one transaction for the whole import, or commit every few hundred files. Run the worker with `thread=True` and update the UI through `call_from_thread`.
   - **If skipped:** First import of a large library takes minutes, and the UI looks frozen.
   - **Status:** ✅ Fixed (plan and results in section 5). 2,001 files: 21.9 s before, 0.05 s after.

7. **"Restart" quits the app** (`app/core/orchestrator.py:36-41`; `app/ui/first_setup.py:337-340`)
   - **Problem:** `AppRestart` sets `first_start = False`, then calls `action_quit`, which exits after 2.5 s. The button says "Restart to start using TUIMusic". The second `if isinstance(message, AppRestart): pass` block is dead code.
   - **Fix:** Set `first_start = False`, `pop_screen()` to reveal the default `MainScreen`, then post `DatabaseUpdate("all")`. Delete the dead block.
   - **If skipped:** A new user's first action ends the app. They must relaunch by hand.
   - **Status:** ✅ Fixed (plan and results in section 5). Finishing setup now switches to `MainScreen` with the imported library.

8. **Normal start builds two main screens** (`main.py:73-75`; `app/core/orchestrator.py:30-35`)
   - **Problem:** `get_default_screen()` returns a `MainScreen`, and `AppStart` then pushes `"main"`, a second `MainScreen`. Both compose every page and load every song.
   - **Fix:** On `AppStart` with `first_start` false, only `pop_screen()`.
   - **If skipped:** Startup does the DB load twice. A hidden screen keeps timers and widgets alive.
   - **Status:** ✅ Fixed (plan and results in section 5). Same as `PLAN.md` Phase 3, steps 1–2.

### Nice to have

9. **Config write is not atomic** (`app/core/config.py:23-25`): `save()` truncates, then dumps, and `restore_to_original` calls it 16 times. A crash mid-write leaves an empty file, which then hits A1. Write to a temp file and `os.replace` it.
10. **Unused sound-effect hooks** (`app/core/audio.py:57-60, 65-70, 79-82`): `sfx_tip_in/out`, `sfx_navigate` and `sfx_confirm` are never called, and their `.wav` files do not exist. Delete them or wire them up (see I6).

Verdict: 1–4 are fixed. Fix 7 (restart quits) next, then 5 and 6.
Lean: about -20 lines possible, no dependencies to drop.
Not checked: macOS/Linux at runtime (A2 was checked by deleting `os.listdrives` in a script). Real-world large-library import timing. `MainScreen` behaviour under the wizard with a missing `~/Music`.

---

## 4. Inconsistencies

Deviations from `docs/ROADMAP.md`, unfinished items and missing functionality in the first-setup flow.

### Against the roadmap

- **I1. Roadmap placement.** "(UI) First setup section - in progress" is listed under Revision 14. It is already the startup path on this branch, which is Revision 10 work. "Unit testing" sits in the same revision, yet the wizard has no tests (R8).
- **I2. Online page vs roadmap.** The page offers LRCLIB, Discord Rich Presence and last.fm. The roadmap describes last.fm as *scrobbling*, while the page says "Fetches additional artist information". ListenBrainz and MusicBrainz are in Revision 10, and classes exist in `app/core/online/`, but the page does not offer them. The page also promises to "download missing album art", which is Revision 17 and has no code.
- **I3. Loading screen.** Roadmap Revision 11 marks it "in progress". `LoadingScreen` and `ExitingScreen` only `sleep(2.5)` and do no work. Every launch into the wizard, and its finish, costs a fixed 5 s.

### Unfinished pages and widgets

- **I4. ✅ Fixed (ThemePicker, see the fix log).** ~~Appearance page has no controls.~~ It shows three text lines. `cf.theme` and `cf.color_scheme` exist, and `ThemePreview` (`app/ui/components/theme.py`) and `THEMES` (`app/ui/pages/settings.py`) can be reused.
- **I5. Playback page has no controls.** It says "Defaults are pre-selected", but nothing is shown. `cf.volume`, `loop`, `shuffle`, `shuffle_algorithm`, `remember` and `resume` exist.
- **I6. Online page has no toggles.** `cf.rich_presence`, `cf.lrc` and `cf.last_fm` exist. Even with toggles, Discord presence and lyrics ignore these settings today (`DEFECT_REPORT.md` A3/A4).
- **I7. Placeholder tip text.** All seven tips are about aircraft, wingmen and special weaponry. They are not about TUIMusic.
- **I8. Stats card is never filled.** "Songs / Albums / Artists: ?" stays as `?`. `_finish` ignores its `import_cnt`.
- **I9. Sound effects not wired.** Tip-in/out, navigate and confirm SFX are defined but never called, and their assets are missing (A10).
- **I10. Dropped.** ~~Drive switching by arrow keys is a stub (R10).~~ The owner dropped this as too much work. Page navigation uses fixed Previous/Next buttons instead. The `Select` in `FileBrowser` still switches drives. The empty `advance_drive` / `retreat_drive` bindings remain and should be deleted (R10).

### Behaviour vs feature description

- **I11. Finish does not restart.** The button and `.claude/skills/verify-tui-music/features/first-setup.md` say "restart", but the app quits (A7).
- **I12. Reset path broken.** Settings → Reset is a documented way back into the wizard. It crashed (A4) and is now fixed, but it is not yet driven in the app.
- **I13. Verification incomplete.** The scan and finish steps of the verify skill have never been driven.

### Documentation gaps

- **I14.** `docs/CONFIGURATION.md`, `docs/INSTALLATION.md` and `docs/ARCHITECTURE.md` are empty (0 bytes). `first_start` and the wizard are not documented anywhere. The README "Features" section is empty.
- **I15.** `docs/KEYBOARD_SHORTCUTS.md` does not list the wizard keys (`m`, `/`; page navigation is now the Previous/Next buttons) or the file browser keys (`backspace`, `escape`).
- **I16.** `docs/CHANGELOG.md` "Unreleased" is empty. The first-setup work in commits `755f750`, `9896ff3` and `b667167` is not logged.

---

## 5. Fix plans: A6–A8

Status: proposed, 2026-12-19. Nothing here is implemented yet.

Order: **A8 → A7 → A6.** A7 depends on A8: once the app builds `MainScreen` only once, finishing the wizard can simply switch to it. A6 is independent and the largest of the three.

These overlap with `PLAN.md` (controller layer and migrations). A8 **is** `PLAN.md` Phase 3, steps 1–2, so do it once, under either plan. A6 must fit `PLAN.md` Phase 4: `LibraryController.import_library` will wrap the method changed here (see A6, step 6).

### A8: build `MainScreen` only once

**Goal:** a normal start creates one `MainScreen`, and `DatabaseUpdate` refreshes the screen the user can see.

1. In `main.py`, delete the `get_default_screen()` override and its comment. Textual's own default is a blank `Screen`. `AppStart` already pushes `"main"` or `"first-setup"` on top of it, so the orchestrator's `AppStart` branch is unchanged.
2. In `app/core/orchestrator.py`, refresh through `self.app.get_screen("main").query_one(...)` instead of `self.app.query_one(...)` in all four `DatabaseUpdate` cases. Store the screen in one local first.
3. Tests:
   - `tests/integration/test_orchestrator_claude.py`: the fake app in `make_app` needs a `get_screen("main")` that returns the object that records `query_one` calls. The `TestDatabaseUpdateDispatch` assertions stay the same.
   - Add one pilot test on the real `TUIMusic`, started in a temp folder (`monkeypatch.chdir`, with `schema.sql` and a `first_start = false` config copied in). Wait for `MainScreen`, then assert that exactly one `MainScreen` is in `app.screen_stack`.
4. Check that nothing else relies on the old default screen. `HarnessApp` in `tests/integration/conftest.py` has its own `get_default_screen`, so it is unaffected.

**Done when:** the new pilot test passes. In a `drive.py` run, adding a playlist refreshes the visible `#playlists_sidebar`.

**Status:** ✅ Fixed as planned (this also covers `PLAN.md` Phase 3, steps 1–2). The new test starts the real `TUIMusic`, asserts one `MainScreen` in `app.screen_stack`, then adds a song and sends `DatabaseUpdate("songs")` and checks the visible table. It fails on the old code (2 `MainScreen`s). The "Done when" playlist check does not apply as written: creating a playlist refreshes the sidebar directly, not through `DatabaseUpdate`. Only Settings' import, update and purge send `DatabaseUpdate("all")`, so the real-app check used **Purge**: the visible songs table went from 3 rows to 0. Before, the refresh went to the hidden default `MainScreen`.

### A7: finishing the wizard opens the app

**Goal:** the last page's button takes the user straight into `MainScreen` with the imported library. It no longer quits.

1. In `app/core/orchestrator.py`, change the `AppRestart` branch to set `self.app.cf.first_start = False`, then call `self.app.switch_screen("main")`. Delete the second, dead `if isinstance(message, AppRestart): pass` block.
   - `switch_screen` replaces the wizard. Its `on_unmount` then runs `SetupAudioPlayback.teardown()`, which stops the BGM.
   - `MainScreen` is built at that moment, after the import, and `SongsView.on_mount` loads `db.get_all_songs()`. No `DatabaseUpdate` is needed. This needs A8 first. Without it, the hidden default `MainScreen` built at startup would still hold an empty list.
2. In `app/ui/first_setup.py`, relabel the button "Start using TUIMusic". The `#restart-button` id can stay. Renaming `AppRestart` to something like `SetupFinished` is optional and not needed for the fix.
3. Tests in `tests/integration/test_orchestrator_claude.py`:
   - Replace `test_action_quit_is_awaited_exactly_once` with a test that asserts `switch_screen` is called once with `"main"`, and `action_quit` is not awaited.
   - Keep the two `first_start` tests.
4. Update the verify recipe `.claude/skills/verify-tui-music/features/first-setup.md`: the finish step expects `screen:MainScreen` and `rows:#songs_view=3`, not `ExitingScreen`.

**Done when:** a `drive.py --first-start` run that imports and then clicks the finish button reaches `MainScreen` with 3 rows, and `config.toml` holds `first_start = false`.

**Status:** ✅ Fixed as planned. `first_start` is now always set to `False`, without the old `if`. A new real-app test finishes setup through `AppRestart`, then checks that the wizard is gone, the songs table shows the import, and `config.toml` saved `first_start = false`. In the real app, a full `--first-start` run imported `3 / 3 files`, clicked the finish button, and reached `MainScreen` with 3 rows. A `--reuse` relaunch went straight to `MainScreen`. `AppRestart` keeps its name; renaming it was optional.

### A6: fast import that does not block the UI

**Goal:** importing a few thousand files takes seconds, and the spinner and progress bar keep moving while it runs.

1. **One connection, one transaction.** In `app/core/database.py`:
   - Move the body of `add_song` into `_insert_song(cursor, song) -> int`. `add_song` keeps its current behaviour by opening a connection and calling it.
   - `import_library` opens one connection, reads `self._get_all_filepaths()` once, skips paths already in that set, and calls `_insert_song` for each new file. It commits once at the end. Close the connection with `contextlib.closing` (see `DEFECT_REPORT.md` A10).
   - Skipping known paths up front replaces the per-file `IntegrityError` rollback. That rollback would undo the whole batch inside one transaction. `import_cnt` now counts only songs actually added (review finding 3).
   - Shortcut, marked in the code: a crash mid-import loses the whole batch. If that matters later, commit every few hundred files.
2. **Run it in a thread.** Make `import_library` a plain `def`, since it no longer needs `await asyncio.sleep(0)`. `scan_library` only walks folders, so it can stay `async`.
3. **Progress without a cross-thread call per file.** In `LibraryScanningPage`:
   - Start the import with `self.run_worker(partial(self.app.db.import_library, path, self._set_path, self._set_count, self._finish_from_thread), thread=True, exclusive=True)`.
   - `_set_path` / `_set_count` only store the value on the page. One attribute write is safe under the GIL. A `set_interval(0.1, self._show_progress)` started in `start_scan` copies them into the spinner, counter and progress bar.
   - `_finish_from_thread` calls `self.app.call_from_thread(self._finish, cnt)` once, and `_finish` stops the interval.
4. **Settings → Import** (`app/ui/pages/settings.py:141-147`): same worker with `thread=True`. Wrap `finish_callback` with `call_from_thread`, because `_post_import_library` calls `notify` and posts `DatabaseUpdate`.
5. **Other callers to update** now that `import_library` is no longer a coroutine:
   - `tests/integration/test_database_claude.py:238, 251, 262`: drop `await`.
   - `tests/formal/test_library_sync.py:90, 186`: drop `asyncio.run(...)`.
   - `.claude/skills/verify-tui-music/scripts/drive.py:113`: drop `asyncio.run(...)`.
   - `tests/integration/test_settings_view_claude.py:158-163` checks `fake_db.import_library.call_args`. With a thread worker, await the worker first (`await pilot.pause()`, or `app.workers.wait_for_complete()`).
6. **Fit with `PLAN.md` Phase 4.** That phase says the controller runs only on the app thread. So `LibraryController.import_library` should start this worker and post `DatabaseUpdate("all")` from the finish callback. It must not run the import on the app thread itself.
7. **Tests:**
   - Importing the same folder twice adds nothing the second time, and the finish count is `0`.
   - Importing a folder with one already-known file and one new file reports `1`.
   - The formal suite must stay green, and it already checks that the DB matches the disk.
   - Speed is checked by hand, not in CI: time an import of 2,000 copies of a seed WAV before and after.

**Done when:** the suite is green, and the 2,000-file import is several times faster. In a `drive.py --first-start` run, `#file-counter` shows values between `0` and the total while the import runs.

**Status:** ✅ Fixed as planned. Measured by hand: 2,001 WAV files took 21.9 s before and 0.05 s after. The cost was one connection and one commit per file. A second import of the same folder now reports `0` instead of `2001`. Progress counts every song file seen, not only new ones, so the bar still reaches the scan total when some files are already known. Tests: importing twice gives finish counts `[2, 0]`, and one known plus one new file gives `[1]` with progress `[1, 2]`. The Settings test checks that the finish callback reaches the app thread. The formal suite is green. In the real app, a `--first-start` run with 2,003 files showed `0 / 2003 files`, then `2003 / 2003 files` and "Importing complete.". Finishing setup opened `MainScreen` with 2,003 rows, and the log had no errors. Not shown: a counter value between `0` and the total. The seed WAVs carry no tags to parse, so the import ends before the first 0.1 s tick. Real MP3/FLAC files are needed to see it. Test note: `create_autospec(Database)` methods look like coroutine functions to `inspect`, so Textual awaits them in a thread worker. The Settings test therefore swaps in a plain `MagicMock` for `import_library`.
