# Defect Report: First-Setup Flow

Date: 2026-12-19 (updated same day with fixes) · Branch: `first-setup` · Sources: `/ponytail-review` and `/ponytail-audit`, both scoped to the first-setup flow

Scope: `app/ui/first_setup.py`, `app/ui/components/file.py`, `app/core/config.py`, `app/core/orchestrator.py`, `SetupAudioPlayback` in `app/core/audio.py`, `Database.scan_library` / `import_library` / `add_song`, `app/ui/loading.py`, `app/ui/exiting.py`, `docs/ROADMAP.md`.

Assumed load: one person running the TUI on their own machine, with a local library of a few thousand files.

For whole-repo findings, see [DEFECT_REPORT.md](./DEFECT_REPORT.md). Refs below: **R** = review, **A** = audit, **I** = inconsistency.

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

Tests: the strict xfails and `pytest.raises` checks that pinned A1, A3 and A4 now assert the fixed behaviour. Four formal-suite findings were fixed too (mixed-case extensions, dotted names, files with no extension, corrupt FLAC). Fixing the `conftest.py` TOML bug (`DEFECT_REPORT.md` R1) unblocked 70 more tests. It also showed a Folders-page crash on Linux (`st_birthtime`), which is now fixed in `app/ui/pages/folders.py`.

Full suite (`tests/unit`, `tests/integration`, `tests/formal`): **241 passed, 1 xfailed, 0 failed, 0 errors**. The one xfail is an unrelated playlist-duration bug.

Still not verified: the wizard run in the real app, and Linux/macOS at runtime. A2 was checked by deleting `os.listdrives` in a script.

### Recommended fix order

| # | Fix | Effort | Ref | Status |
|---|---|---|---|---|
| 1 | Create a full default config (all sections, incl. `build`) when `config.toml` is missing; flip the strict xfail | small | A1 | ✅ fixed |
| 2 | Guard `os.listdrives` (Windows-only); default `drive_idx = 0` | 2 lines | A2 | ✅ fixed |
| 3 | Save the typed path on `Input.Submitted` and set `path_changed = True` | 2 lines | R1 | open |
| 4 | Fix "Select folder": use the highlighted dir, else the current folder; make `PathValidator` require a directory | small | R2 | open |
| 5 | Parse extensions with `Path(file).suffix`; catch per-file errors during import | small | A3 | ✅ fixed |
| 6 | Pass a no-op callback to `purge_library()` in the `AppReset` branch; update the test that pins the crash | 1 line | A4 | ✅ fixed |
| 7 | Finish: pop the wizard and post `DatabaseUpdate("all")` instead of quitting; stop pushing a second `MainScreen` | small | A7, A8 | open |
| 8 | Fix BGM path and start volume; make `m` a toggle; fix `teardown` | small | A5 | open |
| 9 | Allow going back from the scanning page while no import runs; disable "Start scanning" until the count is ready | small | R4, R7 | open |
| 10 | Remove debug toasts, dead stubs and commented code | small | R6, R10, R12 | open |
| 11 | Add one Pilot test for the library page and page gating | small | R8 | open |
| 12 | Build the Appearance / Playback / Online controls; replace placeholder tips | medium | I2, I4–I7 | open |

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

2. **"Select folder" saves the wrong path** (`app/ui/components/file.py:143-149`, `app/core/textual/validators.py:5-9`)
   - **Problem:** It joins the current folder with the highlighted item's *name*. With `..` highlighted in `C:\Users\me\Music`, it saves `C:\Users\me\Music\me`, which does not exist. With a file highlighted, it saves the file. `PathValidator` also accepts files.
   - **Fix:** Use the highlighted item's `path` when it is a non-parent directory. Otherwise use `self.path`. In `PathValidator`, check `Path(value).is_dir()`.
   - **If skipped:** The scan finds 0 files, and the import "completes" with an empty library.

### Should fix

3. **Re-import mixes two libraries** (`app/ui/first_setup.py:301-331`)
   - **Problem:** Import folder A, go back, pick B, import again. The DB now holds A and B. `import_cnt` also counts files that `add_song` skipped as duplicates.
   - **Fix:** Purge before import in `start_scan`. Count only when `add_song` returns an id.
   - **If skipped:** The first library view shows songs from a folder the user rejected, until the next `update_library` deletes them.

4. **Cannot go back from the scanning page before importing** (`app/ui/first_setup.py:197-198`)
   - **Problem:** `retreat_page` is blocked until `is_complete`. A user who sees a wrong count must import the wrong folder before going back.
   - **Fix:** Block only while an import worker runs.
   - **If skipped:** A wrong large folder must be imported in full before it can be fixed.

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

8. **No test for the wizard** (`tests/`)
   - **Problem:** Nothing tests `check_action` gating, path saving or the finish flow. R1 and R2 would have failed one Pilot test.
   - **Fix:** One `app.run_test()` test: type a path, press Enter, press right, assert `cf.library_path` and the page index.
   - **If skipped:** Regressions in the only entry path for new users go unseen.

### Nice to have

9. **Near-copy branches in `check_action`** (`app/ui/first_setup.py:186-211`): `retreat_page` and `advance_page` repeat the same page checks. Compute "page allows leaving" once, then add the bounds check. About -10 lines.
10. **Drive-switch stubs** (`app/ui/components/file.py:57-58, 125-128, 132-135`): `left`/`right` bind to empty actions with swapped names (`left` = advance). Delete them until built. The `Select` already switches drives.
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

6. **Import is slow and blocks the UI** (`app/core/database.py:56-69, 165-185, 485-489`)
   - **Problem:** Each file opens a new SQLite connection and commits its own transaction. The mutagen tag read runs on the UI event loop. At a few thousand files, that means thousands of disk syncs and a stuttering spinner.
   - **Fix:** Use one connection and one transaction for the whole import, or commit every few hundred files. Run the worker with `thread=True` and update the UI through `call_from_thread`.
   - **If skipped:** First import of a large library takes minutes, and the UI looks frozen.

7. **"Restart" quits the app** (`app/core/orchestrator.py:36-41`; `app/ui/first_setup.py:337-340`)
   - **Problem:** `AppRestart` sets `first_start = False`, then calls `action_quit`, which exits after 2.5 s. The button says "Restart to start using TUIMusic". The second `if isinstance(message, AppRestart): pass` block is dead code.
   - **Fix:** Set `first_start = False`, `pop_screen()` to reveal the default `MainScreen`, then post `DatabaseUpdate("all")`. Delete the dead block.
   - **If skipped:** A new user's first action ends the app. They must relaunch by hand.

8. **Normal start builds two main screens** (`main.py:73-75`; `app/core/orchestrator.py:30-35`)
   - **Problem:** `get_default_screen()` returns a `MainScreen`, and `AppStart` then pushes `"main"`, a second `MainScreen`. Both compose every page and load every song.
   - **Fix:** On `AppStart` with `first_start` false, only `pop_screen()`.
   - **If skipped:** Startup does the DB load twice. A hidden screen keeps timers and widgets alive.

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

- **I4. Appearance page has no controls.** It shows three text lines. `cf.theme` and `cf.color_scheme` exist, and `ThemePreview` (`app/ui/components/theme.py`) and `THEMES` (`app/ui/pages/settings.py`) can be reused.
- **I5. Playback page has no controls.** It says "Defaults are pre-selected", but nothing is shown. `cf.volume`, `loop`, `shuffle`, `shuffle_algorithm`, `remember` and `resume` exist.
- **I6. Online page has no toggles.** `cf.rich_presence`, `cf.lrc` and `cf.last_fm` exist. Even with toggles, Discord presence and lyrics ignore these settings today (`DEFECT_REPORT.md` A3/A4).
- **I7. Placeholder tip text.** All seven tips are about aircraft, wingmen and special weaponry. They are not about TUIMusic.
- **I8. Stats card is never filled.** "Songs / Albums / Artists: ?" stays as `?`. `_finish` ignores its `import_cnt`.
- **I9. Sound effects not wired.** Tip-in/out, navigate and confirm SFX are defined but never called, and their assets are missing (A10).
- **I10. Drive switching by arrow keys is a stub** (R10).

### Behaviour vs feature description

- **I11. Finish does not restart.** The button and `.claude/skills/verify-tui-music/features/first-setup.md` say "restart", but the app quits (A7).
- **I12. Reset path broken.** Settings → Reset is a documented way back into the wizard. It crashed (A4) and is now fixed, but it is not yet driven in the app.
- **I13. Verification incomplete.** The scan and finish steps of the verify skill have never been driven.

### Documentation gaps

- **I14.** `docs/CONFIGURATION.md`, `docs/INSTALLATION.md` and `docs/ARCHITECTURE.md` are empty (0 bytes). `first_start` and the wizard are not documented anywhere. The README "Features" section is empty.
- **I15.** `docs/KEYBOARD_SHORTCUTS.md` does not list the wizard keys (`left`, `right`, `m`, `/`) or the file browser keys (`backspace`, `escape`).
- **I16.** `docs/CHANGELOG.md` "Unreleased" is empty. The first-setup work in commits `755f750`, `9896ff3` and `b667167` is not logged.
