# Defect Report

Date: 2026-12-19 (updated same day with fixes) · Branch: `first-setup` · Sources: `/ponytail-review` (uncommitted change) and `/ponytail-audit` (whole repo)

Assumed load: one person running the TUI on their own machine, with a local library of a few thousand files.

---

## 1. Summary

**Overall (as found; R1, A1, A2, A5 and A6 since fixed, see the fix log below):** The app does not survive a fresh install, and the new test suite is red on Windows. The core library sync has real data-loss paths: wrong extension parsing can delete songs, plays and playlist entries. Two online features (Discord presence, lyrics) ignore their on/off settings. Discord presence also floods at 60 updates per second while a song plays, which is why `tuimusic.log` is already 19 MB.

### Test run results (this machine, Windows, Python 3.14)

| Suite | Result |
|---|---|
| `tests/unit`, `tests/integration` | 165 passed, 3 xfailed, **70 errors** (all from one fixture, see R1) |
| `tests/formal` | 4 xfailed (known findings), `test_sync_lowercase_extensions` **flaky**: failed 1 of 4 runs (R5) |
| **After fixes:** all three suites | **241 passed, 1 xfailed, 0 failed, 0 errors**. The xfail is the playlist-duration bug in `get_all_playlists`. The formal suite passed in 6 runs out of 6. |

### Fix log (2026-12-19)

Nothing is committed yet. Details are in [DEFECT_REPORT_FIRST_SETUP.md](./DEFECT_REPORT_FIRST_SETUP.md) (A1–A4 there).

| Ref | Fix | Files |
|---|---|---|
| R1 | `path = '{library_path}'` (TOML literal string) | `tests/integration/conftest.py` |
| A1 | `_create_config` builds every section, including `build`, then calls `reset_config()` | `app/core/config.py` |
| A2 | `purge_library(lambda: None)` | `app/core/orchestrator.py` |
| A5 | One `Database._is_song()` check (`splitext`, lowercased) for scan, import and update; `Song.from_file` lowercases the extension | `app/core/database.py`, `app/core/models.py` |
| A6 | `Song.from_file` catches `MutagenError` and keeps the filename fallback, so a corrupt file is still listed; FLAC year read from the first 4 digits of `DATE` | `app/core/models.py` |
| new | `os.listdrives` is Windows-only (Python 3.12+); the file browser now falls back to `["/"]` and `drive_idx = 0`, so the app imports on Linux/macOS | `app/ui/components/file.py` |
| new | The Folders page crashed on Linux when a file was selected, because `stat().st_birthtime` is missing there. It now falls back to `st_ctime`. Fixing R1 exposed this: the 70 newly running tests included 4 that expected this crash | `app/ui/pages/folders.py` |

Tests that pinned these bugs (strict xfails, `pytest.raises`) now assert the fixed behaviour. That covers four formal findings, the A1 config test, the A2 orchestrator test, the extension tests in `test_database_claude.py`, the FLAC ISO-date test in `test_models.py`, and the 4 Folders tests.

### Recommended fix order

| # | Fix | Effort | Ref (✅ = fixed) |
|---|---|---|---|
| 1 | Make `Configuration` create a full default config when `config.toml` is missing | small | A1 ✅ |
| 2 | Use a TOML literal string (`'...'`) for the library path in `tests/integration/conftest.py` | 1 line | R1 ✅ |
| 3 | Push Discord presence only on play / pause / seek, not every UI tick; check `cf.rich_presence` and `cf.lrc` before any network call | small | A3, A4 |
| 4 | Replace `file.split(".")[1]` with `splitext(file)[1][1:].lower()` in all three places in `database.py`; lowercase the extension in `Song.from_file` | small | A5 ✅ |
| 5 | Catch `mutagen.MutagenError` per file during import; parse FLAC year from the first 4 characters | small | A6 ✅ |
| 6 | Pass a callback (or make it optional) in the `AppReset` branch of the orchestrator | 1 line | A2 ✅ |
| 7 | Fix the LRC regex to capture the timestamp group | 2 lines | A7 |
| 8 | Stop swallowing errors in `Database` writes and close every connection; then re-run the formal suite to see if the flaky failure goes away | medium | A10, R5 |
| 9 | Fix the scripts: `update_version.py` write path, `%1` in `run_l10n.bat`, `pybabel update` instead of `init` for existing locales | small | R2, R3, R4 |
| 10 | Delete dead code (about 120 lines) | small | A18 |

### Troubleshooting notes

- **Flaky formal test (R5):** the failing case is "import `a.mp3`, delete the file, run `update_library`". The row stays in the DB. The same steps pass in a plain script and in 3 of 4 pytest runs. `delete_song` logs and swallows every exception, so the real cause is hidden. The likely suspect is SQLite connections that are never closed (`with connect()` commits but does not close). On Windows, an open connection can lock the file, so a later `DELETE` may fail. To find out, temporarily re-raise in `delete_song` and run `pytest tests/formal -p no:cacheprovider` a few times.
- **Integration errors (R1, fixed):** before the fix, running `pytest tests/integration/test_misc_pages_claude.py -x`. The decisive line is `TomlDecodeError: Reserved escape sequence used`. It comes from `C:\Users\...` being written inside a TOML basic string.
- **Large log file:** `tuimusic.log` is 19 MB. It is written at DEBUG level no matter what `logging_level` says, and has no rotation (A15). It also gets one "queueing song" line every 1/60 s during playback (A3).

---

## 2. Review (uncommitted change)

**What this change does:** It adds a large new test suite: unit, integration and Hypothesis property tests (Hypothesis generates random test cases). It also adds run scripts for app, tests and localization (Babel), adds dev dependencies, and fixes a missing comma in `suy.QUOTES` and an escape bug in `tests/conftest.py`. Two old test files with real tests (`test_helpers.py`) or empty stubs (`test_database.py`) are replaced by `*_claude.py` versions.

### Must fix

**R1. 70 integration tests error on Windows** (`tests/integration/conftest.py`, `_CONFIG_TOML_TEMPLATE`, `path = "{library_path}"`)
- **What this is:** The `real_cf` fixture writes a temp `config.toml` with the test's temp folder as library path.
- **Problem:** On Windows the path holds backslashes (`C:\Users\...`). Inside a TOML `"..."` string they are escape codes, so `toml.load` fails with "Reserved escape sequence used".
- **Fix:** Use a TOML literal string: `path = '{library_path}'`. One character pair, no escaping needed.
- **If we skip it:** 70 tests never run on the developer's own OS.
- **Status:** ✅ Fixed as proposed. All 70 tests now run.

**R2. `update_version.py` reads one file and writes another** (`utils/update_version.py:L15, L23`)
- **What this is:** The script bumps the build number in `config.toml`.
- **Problem:** The change made it read `config.toml` (repo root) but it still writes `../config.toml`. Run from the root, it writes a new file outside the repo, and the real config never changes.
- **Fix:** Use `"config.toml"` in both places.
- **If we skip it:** Build numbers silently stop updating, and a stray `config.toml` appears in the parent folder.

**R3. `run_l10n.bat` uses Bash syntax** (`run_l10n.bat:L2`)
- **What this is:** The Windows script that creates a new translation catalog.
- **Problem:** `$1` is Bash. In a `.bat` file it is passed as the literal text `$1`, so `pybabel` fails on an invalid locale.
- **Fix:** Use `%1`.
- **If we skip it:** The script never works on Windows.

**R4. The l10n scripts wipe existing translations** (`run_l10n.sh:L3`, `run_l10n.bat:L2`)
- **What this is:** The script extracts strings, then runs `pybabel init` for a locale.
- **Problem:** `pybabel init` creates the `.po` file from scratch. Running it again for `vi` overwrites every translated line.
- **Fix:** Run `pybabel update -i locales/messages.pot -d locales` for existing locales. Keep `init` only for a brand-new locale.
- **If we skip it:** Someone loses their translation work by re-running the script.

**R5. Formal test `test_sync_lowercase_extensions` is flaky** (`tests/formal/test_library_sync.py:L155`)
- **What this is:** A property test that checks the DB matches the files on disk after `update_library`.
- **Problem:** It failed 1 run out of 4. After deleting `a.mp3` and updating, the row stayed in the DB. The cause is hidden because `Database.delete_song` swallows errors (see A10).
- **Fix:** First fix A10 (raise or return errors, close connections). Then re-run the test 5+ times to confirm.
- **If we skip it:** The suite fails at random, and a real "ghost song" bug may be in the app.
- **Status:** Not seen in 6 runs since the A5/A6 fixes. The suspected cause (A10) is still open, so this is not closed.

### Should fix

**R6. Test output not ignored by git** (`.gitignore`)
- **What this is:** `run_tests` writes `.coverage`, and Hypothesis writes `.hypothesis/`.
- **Problem:** Neither is in `.gitignore`. `.coverage` already shows as untracked.
- **Fix:** Add `.coverage` and `.hypothesis/` to `.gitignore`.
- **If we skip it:** Local test data gets committed by accident.

**R7. Babel setup has nothing to translate yet** (`babel.cfg`, `locales/`, `run_l10n.*`, `requirements-dev.txt`)
- **What this is:** The localization scaffolding.
- **Problem:** The app has no `_()` calls, so `messages.pot` holds only its header. There is also no `pybabel compile` step, so no `.mo` file would ever be loaded.
- **Fix:** Either wire up `gettext` with one real string and a compile step, or drop the scaffolding until the roadmap reaches it.
- **If we skip it:** Unused files and a dependency to maintain.

**R8. Unused import** (`app/core/models.py:L3`)
- **What this is:** `from pathlib import Path`, added by this change.
- **Problem:** Nothing in the file uses it.
- **Fix:** Delete the line.
- **If we skip it:** Noise.

### Nice to have

**R9. Slow default test run** (`tests/formal/`)
- **What this is:** The Hypothesis suite.
- **Problem:** It takes about 2 min 20 s. The other 238 tests take about 18 s. `run_tests` runs both every time.
- **Fix:** Add a `slow` marker and skip it by default, or lower `max_examples` for local runs.
- **If we skip it:** Developers stop running the tests often.

**R10. Typo in a quote** (`app/core/misc.py:L15`)
- **Problem:** "stars being to whisper" should be "stars begin to whisper".

**Correct in this change:** the comma fix in `misc.py` (two quotes were glued into one string) and the `\\\\` escape fix in `tests/conftest.py`.

**Verdict:** fix R1 to R5 first. **Lean:** about -40 lines possible (R7, R8).
**Not checked:** the doc changes (`README.md`, `docs/*.md`) were not reviewed for accuracy.

---

## 3. Audit (whole repo)

**What this repo does:** TUIMusic is a Textual terminal music player. It imports a local folder of audio files into SQLite, plays them with `just_playback`, and optionally shows lyrics from lrclib.net and "listening" status on Discord. Assumed load: one user, local library of a few thousand files.

### Must fix

**A1. Fresh install crashes on start** (`app/core/config.py:L13-L20, L42-L45`)
- **What this is:** `Configuration` creates `config.toml` if it is missing.
- **Problem:** `_create_config` opens the missing file with `"r+"`, which raises `FileNotFoundError`. Even past that, `reset_config` writes into `self._data` before it exists, and the defaults have no `[build]` section, so `build_string` would raise `KeyError`. `config.toml` is in `.gitignore`, so every new clone hits this.
- **Fix:** Build one default dict with all sections, `dump` it to the file, then `load` as usual.
- **If we skip it:** Nobody but the author can start the app.
- **Status:** ✅ Fixed. Empty sections and a `build` block are created, then `reset_config()` fills and saves the defaults. The build numbers are hand-copied (marked with a `shortcut:` comment).

**A2. "Reset" button crashes** (`app/core/orchestrator.py:L44`)
- **What this is:** The `AppReset` message resets config and empties the library.
- **Problem:** It calls `self.app.db.purge_library()` with no argument, but `purge_library` requires `finish_callback`. Result: `TypeError`.
- **Fix:** `self.app.db.purge_library(lambda: None)`, or give the parameter a default of `None`.
- **If we skip it:** Reset never resets the library.
- **Status:** ✅ Fixed with `purge_library(lambda: None)`.

**A3. Discord presence updated 60 times a second** (`app/ui/main.py:L16, L101-L103` → `app/ui/pages/songs.py:L221`)
- **What this is:** The UI timer runs every 1/60 s and calls `update_progress`, which calls `rp.update`.
- **Problem:** Each call queues a Discord update and writes an INFO log line. Discord accepts only a few presence updates per 20 s, so the queue (unbounded) keeps growing and the presence falls behind. The log file is 19 MB already.
- **Fix:** Call `rp.update` only on play, pause, resume and seek. Remove it from `update_progress`.
- **If we skip it:** Memory and log grow for as long as music plays.
- **Status:** ✅ Fixed on 2026-12-29. `update_progress` no longer calls `rp.update`. Presence changes only on play, pause, resume, seek, a loop back to the start and the end of a song, and `RichPresence`'s thread merges changes and sends the latest at most once every 4 s. In the real app, 5 s of playing made 318 calls before; a whole journey (play, pause, resume, two seeks, next, play to the end) made 7 after. A4 is still open.

**A4. Online features ignore their settings** (`songs.py:L75, L141`, `albums.py:L137`, `playlists.py:L83`, `main.py:L67`)
- **What this is:** Settings has "Rich presence" and "LRC" switches.
- **Problem:** No code reads `cf.rich_presence` or `cf.lrc`. Every played song is sent to Discord and to lrclib.net even when the user turned these off. The Discord thread connects at startup no matter what.
- **Fix:** Guard each `rp.update` and `LRC.get_lyrics` with the setting. Start `RichPresence` only when enabled.
- **If we skip it:** The app shares what the user listens to against their explicit choice.
- **Status:** ✅ Fixed on 2026-12-29. `RichPresence` connects to Discord only while `rich_presence` is on. The Settings switch takes effect at once: on mid-song shows the current song, off clears the activity and disconnects. With `lrc` off, nothing is sent to lrclib.net and the lyrics view says lyrics are off; `lrc` applies from the next song. In the real app, from the default config, a played song made no Discord connection and no lrclib.net request; turning the switches on made both.

**A5. File-name parsing loses or deletes songs** (`app/core/database.py:L33, L58, L77`; `app/core/models.py:L69`)
- **What this is:** Scan, import and update decide which files are audio by their extension.
- **Problem:** `file.split(".")[1]` takes the text after the *first* dot. `01. Intro.mp3` is skipped, and a file with no dot (`README`) raises `IndexError` and aborts the whole import. `import_library` lowercases the extension but `update_library` does not, so `Song.MP3` is imported, then deleted on the next update with its plays and playlist entries. `Song.from_file` also matches `".mp3"` case-sensitively. Three xfail tests in `tests/formal` confirm these.
- **Fix:** Use `splitext(file)[1][1:].lower() in self.SONG_EXTENSIONS` in all three places, and `.lower()` in `from_file`.
- **If we skip it:** Users lose play counts and playlists after a routine library update.
- **Status:** ✅ Fixed as proposed, through one shared `Database._is_song()`.

**A6. One bad file stops the whole import** (`app/core/models.py:L99-L109`; `database.py:L58-L66`)
- **What this is:** `Song.from_file` reads tags with mutagen.
- **Problem:** A FLAC `DATE` tag like `2020-05-01` makes `int(year_val)` raise `ValueError`. A truncated FLAC raises `mutagen.flac.error`, and only `FLACNoHeaderError` is caught. Neither is caught in `import_library`, so the import stops at that file.
- **Fix:** `year = int(year_val[:4])`, and wrap the per-file call in `import_library`/`update_library` in `except MutagenError` (log and skip).
- **If we skip it:** One downloaded file with a full date blocks the whole library.
- **Status:** ✅ Fixed. `MutagenError` is caught inside `Song.from_file` instead of per file in the loops, so a corrupt file is imported with filename metadata rather than skipped. The year comes from the first 4 digits.

**A7. Synced lyrics never show** (`app/core/online/lrc.py:L77-L79`)
- **What this is:** `parse_lyrics` turns `[mm:ss.xx] text` lines into timed lyrics.
- **Problem:** It passes `match.group(0)` (the whole line, starting with `[`) to `parse_time`, so `int("[0")` raises `ValueError`. The worker swallows it and the view shows "No lyrics found." Confirmed: `LRC.parse_lyrics('[00:12.34] hello')` raises.
- **Fix:** Regex `\[(\d{2}:\d{2}\.\d{2})\]\s*(.*)`, then `parse_time(match.group(1))` and lyric `match.group(2)`.
- **If we skip it:** The lyrics feature never works.

**A8. Completions undercount on loop** (`app/ui/pages/songs.py:L222-L225`)
- **What this is:** When a song ends, `finish_progress` adds 1 to its completions.
- **Problem:** It writes `self._song.completions + 1` from the object loaded at song start. With loop on, every replay writes the same number, so 5 loops count as 1.
- **Fix:** Increment in SQL: `UPDATE songs SET completions = completions + 1 WHERE id = ?` (same for plays).
- **If we skip it:** Statistics are wrong for anyone who uses loop.

**A9. Albums with the same name are merged** (`app/core/database.py:L473-L484`, called from `add_song`)
- **What this is:** `_get_or_create_id` finds or creates an album row.
- **Problem:** It looks albums up by name only. "Greatest Hits" by two artists becomes one album with the first artist's name and year.
- **Fix:** For `albums`, look up by `name` and `artist_id`.
- **If we skip it:** Album pages mix songs from unrelated artists.

**A10. Database writes hide failures and leak connections** (`app/core/database.py:L165-L217, L485-L489`)
- **What this is:** `add_song`, `update_song` and `delete_song` catch every exception and only log it. `_get_connection` opens a new connection per call.
- **Problem:** Callers report success anyway (for example "removed N songs"). `with connect()` in sqlite3 commits but does **not** close, so connections pile up until garbage collection. On Windows this can lock the file. This is the likely cause of the flaky formal test (R5).
- **Fix:** Use `contextlib.closing(self._get_connection())` together with `with conn:`. Let unexpected errors raise. Keep only the `IntegrityError` skip.
- **If we skip it:** Silent data drift between the disk and the DB.

**A11. First-setup audio never plays** (`app/core/audio.py:L57-L61, L81-L85`)
- **What this is:** `SetupAudioPlayback` plays music and sound effects on the first-setup screen.
- **Problem:** Paths are `./assets/setup/...`, but the file is in `app/assets/setup/bgm.mp3`, and the four `sfx_*.wav` files do not exist. `teardown` checks `_sfx.active` but stops `_bgm`.
- **Fix:** Point paths at `./app/assets/setup/`, add or drop the sfx files, and use `self._sfx.stop()`.
- **If we skip it:** First setup is silent, and a playing effect is never stopped.

### Should fix

**A12. UI freezes during library update** (`app/ui/pages/settings.py:L195-L199` → `database.py:L70`)
- **What this is:** The "Update library" button.
- **Problem:** `update_library` is synchronous and runs on the UI thread. It walks the folder and reads tags for every new file. With thousands of files, the TUI freezes until it finishes. Import already runs async.
- **Fix:** Run it in a Textual worker (`@work(thread=True)`) and post the result with `call_from_thread`.
- **If we skip it:** The app looks hung on big libraries.

**A13. Widgets updated from a background thread** (`app/ui/pages/songs.py:L226-L236`)
- **What this is:** `PlaybackInfo.update_info` is a `@work(thread=True)` worker.
- **Problem:** It calls `query_one(...).update(...)` directly from that thread. Textual widgets are not thread-safe, so labels can render half-updated or raise at random.
- **Fix:** Drop `thread=True`. The work is a few label updates and one quick DB write.
- **If we skip it:** Rare, hard-to-reproduce UI glitches.

**A14. Lyrics request can hang forever** (`app/core/online/lrc.py:L41, L59`)
- **What this is:** `requests.get` to lrclib.net.
- **Problem:** No `timeout`. On a stalled network the worker thread never returns.
- **Fix:** `get(..., timeout=5)`.
- **If we skip it:** Stuck threads pile up while songs change.

**A15. Logging ignores the setting and never rotates** (`main.py:L22-L30`)
- **What this is:** Global logging setup.
- **Problem:** The level is hard-coded to `DEBUG`, and `cf.logging_level` is never applied. `FileHandler` grows without limit (19 MB now). The log also contains every file path played.
- **Fix:** Use `RotatingFileHandler(maxBytes=..., backupCount=1)` and set the level from config after it loads.
- **If we skip it:** The disk fills slowly, and the "Logging level" setting does nothing.

**A16. Albums stay after their songs are gone** (`app/core/database.py:L219-L241`)
- **What this is:** `get_all_albums` lists every album row.
- **Problem:** When `update_library` removes songs, their album and artist rows remain. The albums page shows empty albums.
- **Fix:** After removing ghosts, run `DELETE FROM albums WHERE id NOT IN (SELECT album_id FROM songs WHERE album_id IS NOT NULL)`.
- **If we skip it:** The album grid fills with empty entries over time.

**A17. Wrong id in a log message** (`app/core/database.py:L422`)
- **Problem:** It prints `playlist id={song_id}`. It should be `playlist_id`.

### Nice to have / Lean

**A18. Dead code to delete** (about -120 lines)
- `app/core/filesystem.py`: `process_file` is never called, and its `.aac` branch uses an undefined `f` (`NameError`). Delete the file.
- `app/core/shuffle.py`: empty `FisherYates` / `InfinitePermutation` classes. The "Shuffle algorithm" setting has no effect. Hide the option until it exists.
- `database.py:L518-L528` `random_func` + `__main__`; `__main__` blocks in `models.py`, `audio.py`, `lrc.py`, `helpers.py` with hard-coded `E:\python\...` paths.
- `orchestrator.py:L40-L41`: a second `if isinstance(message, AppRestart): pass`.
- `presence.py:L10` `CLIENT_ID` duplicates the id in `main.py:L67`. Keep one.
- `RichPresence.pause` / `resume` only log. `LRC.get_lyrics_cached` is never called.
- `helpers.py` `process_frame_2`: the `str` branch and the fallback both `return frame`.

**A19. Duplicate `__str__` / `to_dict`** (`app/core/models.py`)
- **Problem:** `Album`, `Song` and `Playlist` each copy the same two methods.
- **Fix:** Use one small mixin, or the dataclass default `__repr__`.

**Verdict:** fix A1 (startup) and A3 to A6 (privacy, data loss) first. **Lean:** about -150 lines, -0 dependencies possible.
**Not checked:** `app/ui/first_setup.py`, `app/ui/components/file.py` and `app/ui/modals.py` were only skimmed. The app was not launched. Audio playback and Discord were not tested live.
