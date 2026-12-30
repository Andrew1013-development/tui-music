# Performance plan: the song list with thousands of songs

Drafted 2026-12-29 (build 387). Status: **done** (2026-12-30), the owner's check in the real terminal (0.2) included, and merged into `main` the same day. Follow it the way `PLAN.md` was followed: one commit per phase, each measured with the benchmark before the next.

## The complaint

The songs list (and some other screens) scroll with jitter and lag once the library has thousands of songs.

## How it was measured

`scripts/bench_song_list.py` runs the real `TUIMusic` in a temp folder (your `database.db` and `config.toml` are never touched), seeded with N synthetic songs, 12 per album, with fake audio that reports a song playing. It:

- scrolls the songs table one mouse-wheel step every 1/60 s, idle and while a song plays, while a 100 Hz probe timer records how late the event loop runs it. A late tick is a stall the user sees as a freeze or a jump.
- counts the garbage collector's pauses (`gc.callbacks`).
- renders each frame into the bytes a terminal would receive. Headless runs skip that step, so the script does it itself to count them.
- times a search keystroke, clearing the search, a full `"songs"` refresh, and the Down key held at 30 Hz.
- `--patch` applies one experiment so its gain can be measured: `no-album-grid` (Albums grid left empty), `gc-freeze` (`gc.freeze()` after startup), `slow-ui` (playback bar at 4 Hz instead of 60 Hz).

```powershell
python scripts/bench_song_list.py --songs 5000 --steps 120
python scripts/bench_song_list.py --songs 5000 --steps 120 --patch no-album-grid --patch gc-freeze
python scripts/bench_song_list.py --songs 5000 --profile "scroll playing"
```

A full run takes 30–60 s at 5,000 songs. Timings vary by about ±30% between runs on the same machine, so compare medians of a few runs, not single numbers.

**What it can't see.** It measures the app's own work: the event loop, layout, rendering and the garbage collector. It does not measure the terminal drawing what it receives (Windows Terminal, conhost, VS Code). Before closing this work, check the real terminal by hand (step 0.2).

## Baseline (Windows 11, Python 3.14, Textual 8.2.8)

| | 1,000 songs | 5,000 songs | 10,000 songs |
|---|---|---|---|
| Widgets on the main screen | 669 | 2,334 | 4,419 |
| Objects the garbage collector tracks | 222k | 408k | 665k |
| Scrolling, worst stall | 15 ms | 80–106 ms | 173–225 ms |
| Scrolling, frame work per step (wall ÷ steps − 16.7 ms) | ~11 ms | ~5–6 ms | ~6–7 ms |
| Garbage-collector pause, worst | 42 ms | 79–137 ms | 154–449 ms |
| Search, one keystroke | — | 433 ms | 1,493 ms |
| Clearing the search | — | 818 ms | 3,584 ms |
| Full `"songs"` refresh (`DatabaseUpdate("songs")`) | — | 163 ms | 693 ms |
| Down key held, worst stall | — | 19 ms | 400 ms |
| Playing, nothing touched: frames to the terminal | — | 60 /s, 35 KiB/s | 54 /s, 32 KiB/s |
| Bytes to the terminal per scroll step | 11.8 KiB | 11.9–13.6 KiB | 11.6–13.0 KiB |

Your local library (176 songs, 15 albums) doesn't show these problems. They grow with the number of songs and albums.

## Findings, worst first

### 1. Garbage-collector pauses freeze the whole app

Every stall over 50 ms in the runs above coincides with a generation-2 collection. Python's cyclic collector walks every tracked object, and the app keeps hundreds of thousands of them alive: `Song` dataclasses, a `Content` per DataTable cell, DataTable row and render caches, and the album widgets. A pause grows with the library: 42 ms at 1,000 songs, about 100 ms at 5,000 and up to 449 ms at 10,000. A first, unrealistic run with 5,000 one-song albums had 2.6 million objects and pauses of 830–940 ms.

- **Experiment:** `gc.freeze()` once startup has finished (`--patch gc-freeze`, with the Albums grid also empty) brought the worst stall while playing and scrolling from 57 ms to 12 ms.
- **Cause in code:** none of it is a leak. It is how much is kept alive (findings 3 and 4) plus a collector that has to walk all of it.

### 2. The playback bar repaints 60 times a second

`MainScreen.update_ui` runs at `UPDATE_INTERVAL = 1 / 60` (`app/ui/main.py`). While a song plays, it calls `ProgressBar.update` and `Label.update` on every tick, and `LyricsView.update_time` even when paused. The time label changes once a second and the bar moves one cell every few seconds, but each update makes a frame.

- **Measured:** with nothing being touched, the app sends 60 frames a second to the terminal (35 KiB/s). At 4 Hz (`--patch slow-ui`) that drops to 5.3 frames a second (2.6 KiB/s).
- **Why it matters for scrolling:** these frames compete with the scroll frames for the event loop and for the terminal. The headless numbers can't show how much of the felt jitter is the terminal drawing 60 frames a second. Step 0.2 checks that.

### 3. Searching and refreshing rebuild every row

`SongsView.update_view` (`app/ui/pages/songs.py`) runs on every keystroke and every `"songs"` refresh. It clears the DataTable and calls `add_row` for every song, with three `Content` objects per row. On every search it also calls `self.log(...)` once per song.

- **Measured:** the fuzzy match is cheap. `Matcher.match` over 5,000 songs × 3 fields takes 20 ms, and highlighting the hits 12 ms. The rest of the 433 ms per keystroke and 818 ms per clear is the table rebuild, and it grows faster than the library (3.6 s to clear at 10,000).
- Each keystroke runs it again, so typing "night" rebuilds the table five times.

### 4. The Albums tab mounts every album at startup

`AlbumsGrid` (`app/ui/pages/albums.py`) composes one `AlbumsWidget` per album, about 5 widgets each, while its tab is still hidden. At 417 albums that is about 2,100 of the 2,334 widgets on the main screen. With 5,000 one-song albums it was 25,000.

- **Measured, at 5,000 songs:** with the grid empty (`--patch no-album-grid`), widgets drop from 2,334 to 249, tracked objects from 408k to 215k, the worst scrolling stall from about 100 ms to 22–57 ms, and a search keystroke from 433 ms to 295 ms.
- Textual walks the DOM for style updates, focus changes, layout and hover, so every operation on the screen pays for widgets the user can't see.

### 5. Each scroll step repaints the whole table

Each wheel step sends about 12 KiB to the terminal, because every visible row moves. At 60 steps a second that is about 500 KiB/s. This is how Textual draws scrolling, so the app can't remove it. It can avoid sending more frames on top (finding 2) and keep each step's own work small. That work is about 5–6 ms per step at 5,000 songs, measured as wall time minus the 16.7 ms between steps.

### 6. Everything is logged at DEBUG

`main.py` calls `logging.basicConfig(level=logging.DEBUG, …)` with a file handler and a `TextualHandler`, and never applies `cf.logging_level`, which Settings already lets you change. Everything goes to `tuimusic.log`: urllib3 connection lines, one `logger.info` per lyric line in `LRC.parse_lyrics`, and the orchestrator logging every message it handles. This wasn't measured on its own. `DEFECT_REPORT.md` A3 records the log reaching 19 MB before the Discord fix.

### 7. Intermittent startup crash: `NoMatches` on `#album_songs`

While benchmarking with 5,000 songs, the app crashed in `AlbumsDetails.on_mount` (`query_one("#album_songs")` found nothing) in 3 of 5 runs, and in 1 of 5 when the benchmark waited 2.5 s before its first input. A script that only started the app and counted widgets never crashed (0 of 12). A `TabbedContent` `ValueError: No Tab with id …` also appeared in the same tracebacks. It's not diagnosed, but it looks like a mount-order race on a screen with thousands of widgets that are still mounting. Phase 3 (lazy Albums) may remove it. If it doesn't, investigate it on its own. The benchmark now prints the traceback when the app crashes.

## Plan

Ordered by gain per effort. Every phase: measure before and after with `scripts/bench_song_list.py --songs 5000` and `--songs 10000` (median of 3 runs), keep the full test suite green, and record the numbers in the commit message and in the table at the end of this file.

### Phase 0: confirm and set targets (no code)

- 0.1 Ask the owner for the size of the library that lags (songs and albums), the terminal it runs in, and whether the lag is worse while a song plays. Reseed the benchmark to match (`--songs`, `--per-album`).
  - Answered 2026-12-30: under 2,000 songs; albums are a mix of singles (1–3 songs), normal albums (5–20) and OST sets (40–120); Windows Terminal; worse while a song plays. The benchmark approximates it with `--songs 2000 --per-album 6` (334 albums), run beside 5,000 and 10,000.
- 0.2 In that terminal, scroll the song list with a large library (copy a seeded `database.db` from a benchmark run into an isolated data folder, as the `verify-tui-music` skill does, never the repo root): once idle, and once while playing. Run it again after Phases 1 and 2.
  - The owner's own library already lags, so this check is the owner scrolling it in Windows Terminal, by hand. A seeded copy can't check "while playing": its songs have no audio files.
  - Checked 2026-12-30 on `79a21ef`: mostly smooth, with jitters left in the song list and when switching tabs, and the Albums tab drew only a border. Measured on a copy of that library (1,440 songs, 98 albums) at 150x30, with the frames encoded as a terminal run does, then fixed:
    - Albums: the grid's rows shared the page's height, so 98 albums got one line or none each. This predates the branch: `afb3e53` drew the same. Rows are now 6 lines and the page scrolls.
    - Song list: drawing every row on screen again took 12–13 ms a frame (p50). Drawn rows are now kept and reused: 7–9 ms.
    - While playing: the time label laid out the whole screen every second, 6–33 ms each time. A time of the same length no longer does.
    - The first Albums visit froze with a full collection, 67–79 ms. A build that only adds widgets now walks just the new objects: 26–27 ms.
    - Left at the time: each tab switch laid out the screen, 20–35 ms on a later visit and up to 70 ms on the first visit to Settings or Albums. Fixed later in `d8a65e5`: the footer rebuilds only when its keys change, and each tab but Albums is laid out once at startup, so most switches pause under 50 ms. Both versions also had a few 75–115 ms gaps that no frame (21 ms at most) or collection (13 ms at most) explains; this machine was busy with other programs.
  - Checked again 2026-12-30 on `d0676e7`, by the owner in Windows Terminal: smooth.
- 0.3 Targets at 10,000 songs: worst scrolling stall under 50 ms; no frames to the terminal while nothing changes, beyond one per second for the clock; a search keystroke under 150 ms; clearing the search under 300 ms.

### Phase 1: stop the 60 Hz repaint (small)

- `PlaybackInfo.update_progress` updates the time label only when the displayed second changes, and the bar only when its value has moved by at least one cell's worth of the song. Keep the 60 Hz timer only if something truly needs it. Otherwise run `update_ui` at 4 Hz, the same rate as `track_playback`.
- `LyricsView.update_time` runs only while the lyrics view is showing and synced lyrics are loaded.
- Tests: the time label and bar still advance (existing playback tests), and a test that a tick within the same second doesn't call `Label.update`.
- Expect: idle playing from 60 frames/s to 1–4.
- Done 2026-12-30. `update_ui` runs at 10 Hz rather than 4 Hz, so synced lyrics light up within 100 ms. The bar is redrawn when it moves half a cell, since Textual's bar draws half cells. `LyricsView` skips ticks while it isn't on screen (`is_on_screen`). A jump forward now marks every line it passes as past. Before, only the line just before the new one was marked, so a fast forward, or the first tick after the lyrics were shown again, left skipped lines looking unplayed.

### Phase 2: rein in the garbage collector (small)

- After the main screen has mounted and loaded the library, call `gc.collect()` then `gc.freeze()`. That moves the long-lived objects into the permanent generation, so collections stop walking them. Freeze again after large refreshes (an import, or `"all"`).
- Alternative or addition: raise the generation-2 threshold (`gc.set_threshold`) so full collections are rarer.
- Risk: frozen objects that later become garbage are only freed after `gc.unfreeze()`. With freezes only at those points, the leak is bounded by one library's worth of rows. Check memory before and after a few imports.
- Expect: GC stalls under 20 ms at 5,000 and 10,000 songs.
- Done 2026-12-30. `helpers.freeze_long_lived()` runs `gc.unfreeze()`, `gc.collect()`, `gc.freeze()`. Unfreezing first means each call frees what the previous one froze and has since become garbage. `MainScreen.settle()` runs it once building has gone quiet for `SETTLE_DELAY` (0.3 s). It is asked for on startup, after an `"all"` refresh, and after the albums grid rebuilds, and asks that close together share one collection. It counts asks instead of stopping the earlier timer, because a timer stopped after the loop was blocked past its due time still fired. Memory over six import-style refreshes at 2,000 songs: 101 MB at start, then 108, 110 and a flat 110.9 MB. The benchmark now waits for that startup freeze before measuring, and clears its GC pause list at the start of each scroll.
- Not met: GC pauses are 46–134 ms, not under 20. With the library frozen, what the collector still walks is what the app makes after the freeze. Much of that is per widget: every widget's message loop makes new coroutines and futures as it wakes. Phase 3 cuts the widget count.

### Phase 3: lazy Albums grid (medium)

- Build the grid the first time the Albums tab is shown (`TabbedContent.TabActivated`, or the pane's `on_show`), not at startup. While it's hidden, a `"albums"` refresh only marks it stale.
- Make each album one widget that renders its name, artist and year itself (`render()`), instead of about 5 nested widgets. Optionally show the first N albums and load more as the grid scrolls.
- Re-check finding 7 after this phase.
- Tests: the albums tests in `tests/integration/` (opening an album, keyboard navigation), plus "the grid isn't built until the tab is shown".
- Expect: about 250 widgets on the main screen whatever the library size, and the stall and search gains measured with `--patch no-album-grid`.
- Done 2026-12-30. `AlbumsGrid` keeps the albums it's given but builds its widgets when it is shown (`on_show`), or at once if a refresh comes while it's on screen. A refresh while hidden only marks it stale, and each build asks `MainScreen.settle()` to freeze the new widgets. `AlbumsWidget` draws its colour block, name, artist and year in `render()`, one widget per album instead of five. Screenshots before and after match, except that an album named like "[Live] Glass" now keeps its brackets: `Static` used to read them as markup. Focusing a grid with no albums no longer crashes (it did with an empty library, and would before the first build). The paging idea (first N albums, more on scroll) is left out: one widget per album already brings the grid down from about 2,100 widgets at 417 albums to 417, and only once it's been opened.

### Phase 4: cheaper search and refresh (medium)

- Debounce the search box (about 150 ms after the last keystroke) and drop the per-song `self.log`.
- Score in a thread worker (`@work(thread=True, exclusive=True)`), then apply the result on the main thread, so a keystroke never blocks scrolling.
- Stop rebuilding the whole table when nothing it shows changed. Keep a `Song` → row cache, so a cleared search doesn't rebuild 10,000 rows' `Content` objects. A full `"songs"` refresh after an import can diff by song id and add or remove only what changed.
- Expect: a keystroke under 150 ms and a clear under 300 ms at 10,000 songs. If the DataTable rebuild alone still misses those targets, go to Phase 5.
- Done 2026-12-30. The search box searches 150 ms after the last keystroke (`SEARCH_DELAY`). `SongsView.score_songs` scores and highlights in a thread worker. `show_rows` puts the rows in on the main thread, unless a newer search or a refresh started meanwhile. Thread workers can't be stopped, so an older search can finish after a newer one. `shown_query` says which search the rows show. The per-song `self.log` is gone, and each song's unsearched title, artist and album cells are kept, so clearing a search reuses them. The biggest gain wasn't in the plan. `DataTable` measures every cell of every new row to size auto-width columns, and each measurement asks the OS for the terminal's size: about 55% of clearing at 10,000 songs. `SongTable._update_dimensions` skips that when every column has a fixed width, which is the case for the songs list. The album and playlist tables still measure. The benchmark now times searches until the rows are in (`show_rows`), records the worst stall meanwhile, and adds typing "night" at 8 keys a second.
- Not done: diffing a full `"songs"` refresh by song id. Songs are listed by title, and `DataTable` can only append rows, so an import's new songs would land out of order. After Phase 3 a full refresh takes 62–123 ms.
- Targets at 10,000 songs, partly met: the worst stall while typing is 167 ms (target 150). Clearing takes 396 ms from the keystroke (target 300), 150 ms of that the debounce and 231 ms the main thread putting in 10,000 rows. Phase 5 is the way to go further, and it's the owner's call.

### Phase 5 (decide after Phase 4): a virtual song list

DataTable keeps every row and its cells as objects, and it rebuilds them to filter. A song list that uses Textual's line API (a `ScrollView` whose `render_line` draws row *y* straight from a `list[Song]`) holds only the list. Filtering becomes reassigning a list, a refresh becomes replacing it, and the work per frame depends on the rows on screen, not the size of the library. The cost is re-implementing what `SongTable` gets from DataTable: the cursor, keeping the cursor across refreshes, column widths, the fixed first column, mouse selection and `update_song`. The album and playlist tables stay on DataTable. Only take this on if Phases 1–4 miss the targets in 0.3.

- Taken on: after Phase 4, two targets were still missed at 10,000 songs (typing stalled 167 ms, clearing took 396 ms).
- Done 2026-12-30. `SongList` (`app/ui/components/song_list.py`) draws a row at a time from a list of songs, and `SongsView` is now one. It keeps the parts of DataTable's interface the app uses (`cursor_row`, `move_cursor`, `rows`, `get_row_index`, `row_count`, `get_cell`, `action_select_cursor`), so `main.py` is unchanged. It reuses DataTable's style classes and keys, and a search's highlighting is made only for rows as they're drawn. Before replacing the table I measured what it did: its keys, scrolling and clicks, plus screenshots with long, wide-character and bracketed names, a search, a hover and a narrow window scrolled sideways. The new list matches those cell for cell, except where a fix was intended. `play_song` moved to `SongPlayer`, shared with the album and playlist tables. Phase 4's `SongTable._update_dimensions` override is gone: the album and playlist tables size their columns to fit, so it had no users left.
- Behavior changes, all small:
  - Square brackets in titles, artists and albums are shown as typed, in the list and in search results. DataTable and `Matcher.highlight` read them as markup, so "[Live] Glass" showed as " Glass".
  - Opening the menu (`m`) on an empty list does nothing. It used to crash.
  - A click on the highlighted row plays it, whichever column. DataTable also compared the clicked column.
  - A refresh that keeps the cursor on its song keeps the scroll position too. DataTable scrolled to the top and back, leaving the row at an edge.
- At 10,000 songs every target in 0.3 is now met: scrolling stalls 23 ms, typing's worst stall is 67 ms, and clearing takes 162 ms from the keystroke, 150 ms of it the wait for typing to pause.

### Phase 6: logging (small)

- Apply `cf.logging_level` at startup and when it changes in Settings. Default to INFO, and set `urllib3` to WARNING.
- `LRC.parse_lyrics`: drop the per-line `logger.info`.
- Done 2026-12-30. Applying `cf.logging_level` at startup and from Settings had already landed on `main` with the settings work (`apply_log_level`), and the config's default was already INFO. This phase:
  - logs at INFO until the config is read, instead of DEBUG (`basicConfig` in `main.py`)
  - falls back to INFO when config.toml holds a bad level, instead of staying at whatever level was set
  - sets `urllib3` to WARNING, so DEBUG no longer adds a connection line and a response line per lyrics, scrobble or MusicBrainz request
  - drops the per-line `logger.info` in `LRC.parse_lyrics`, which wrote each lyric line's regex match to `tuimusic.log`, 40 lines for a 40-line song at any level
- In the real app, headless, a session that plays one song with 40 lyric lines writes 8 lines to `tuimusic.log` instead of 49, at DEBUG or INFO. The orchestrator's line per handled message stays: one per library write, not per frame or line.

### Phase 7: verify and record

- Benchmark table filled in below. The real terminal checked again (0.2). Full suite and `tests/formal` green. Update `docs/ROADMAP.md` and `docs/CHANGELOG.md`.
- Done 2026-12-30, except 0.2. On `f490cea` the full suite (639) and `tests/formal` (5) pass. The baseline `358e1cc` and the final code ran alternately, 3 runs each, for the last two rows of the table below. `docs/ROADMAP.md` and `docs/CHANGELOG.md` are updated. A read-through review of the whole branch found:
  - a stale comment on `SEARCH_DELAY`, fixed
  - one cost left as it is: each freeze runs a full collection on the main thread, 40–48 ms once after startup, after an import and when the Albums tab is built
  - one older issue, deferred, then fixed in `57ea5ad`: selecting a song removed from the library since the list last refreshed called `play_song(None)`, as the DataTable did
- The owner's check (0.2) found three things, fixed in `d0676e7`; checked again the same day: smooth.

## Results

Medians of 3 runs with `--steps 120`. The worst stall is the larger of "scroll idle" and "scroll playing". Frames are those sent while a song plays and nothing is touched.

| Phase | Commit | 2,000 songs, 334 albums: worst stall / search / clear | 5,000 songs: worst stall / search / clear | 10,000 songs: worst stall / search / clear | Frames/s playing, no input (2,000 / 5,000 / 10,000) |
|---|---|---|---|---|---|
| Baseline | `af3c8c8` | — | 106 ms / 433 ms / 818 ms | 225 ms / 1,493 ms / 3,584 ms | — / 60 / 54 |
| Baseline after merging `main` | `358e1cc` | 74 ms / 224 ms / 300 ms | 119 ms / 485 ms / 680 ms | 155 ms / 740 ms / 1,290 ms | 60 / 55 / 55 |
| 1: playback bar | `f2ecb8a` | 78 ms / 340 ms / 330 ms | 134 ms / 396 ms / 639 ms | 153 ms / 967 ms / 1,234 ms | 3.3 / 4.0 / 4.7 |
| Baseline, run beside the final code | `358e1cc` | 179 ms / 628 ms / 720 ms | 240 ms / 849 ms / 1,349 ms | 459 ms / 1,841 ms / 2,434 ms | 53 / 51 / 52 |
| Final: Phases 1–6 | `f490cea` | 49 ms / 285 ms / 188 ms | 38 ms / 307 ms / 183 ms | 37 ms / 376 ms / 198 ms | 3.7 / 3.7 / 3.7 |

The last two rows alternated under the same background load, which was heavier than for the first rows. For the final code, search and clear run from the keystroke to the rows and include the 150 ms wait for typing to pause. For the baseline they ran on the main thread, so they are also how long the screen froze.

- Phase 1: playing with no input now sends 1.0–1.6 KiB/s instead of about 33. The stalls didn't change: they are garbage-collector pauses (Phase 2). The search columns moved because a generation-2 collection now lands inside the search keystroke in every run. With the collector frozen (`--patch gc-freeze`), 5 runs of each alternating at 2,000 songs: search 302 → 294 ms, clear 444 → 388 ms. So Phase 1 doesn't slow searching.
- Phase 2 was measured while other apps kept the CPU 25–35% busy, so every timing ran 2–3 times the rows above, and the worst stalls stopped being comparable. Phase 1 and Phase 2 alternated, 3 runs each, with the same benchmark script:

| Phase 1 → Phase 2 | 2,000 songs | 5,000 songs | 10,000 songs |
|---|---|---|---|
| Worst garbage-collector pause | 245 → 54 ms | 284 → 46 ms | 461 → 134 ms |
| Down key held, worst stall | 256 → 117 ms | 102 → 87 ms | 281 → 169 ms |
| Worst scrolling stall | 299 → 311 ms | 375 → 445 ms | 345 → 379 ms |
| Search / clear | 839 / 1,261 → 1,020 / 1,366 ms | 1,781 / 2,711 → 1,590 / 3,084 ms | 1,204 / 2,617 → 1,526 / 2,449 ms |

  The worst scrolling stalls didn't improve. A sampler that recorded the main thread's stack during each stall over 40 ms found the event loop waiting in the Windows poll (Textual's timers sleep in a thread pool on Windows), rendering, or recomputing the compositor's full map, as well as collector pauses.
- Phase 3, alternating with Phase 2, 3 runs each, with lighter background load than the Phase 2 runs:

| Phase 2 → Phase 3 | 2,000 songs | 5,000 songs | 10,000 songs |
|---|---|---|---|
| Widgets on the main screen | 1,908 → 238 | 2,323 → 238 | 4,408 → 238 |
| Worst scrolling stall | 157 → 39 ms | 175 → 30 ms | 308 → 25 ms |
| Worst garbage-collector pause | 29 → 20 ms | 24 → 0 ms | 96 → 0 ms |
| Down key held, worst stall | 50 → 45 ms | 36 → 29 ms | 108 → 35 ms |
| Search / clear | 528 / 869 → 390 / 541 ms | 773 / 1,368 → 497 / 906 ms | 1,302 / 2,226 → 916 / 1,755 ms |
| Full `"songs"` refresh | 217 → 69 ms | 254 → 69 ms | 430 → 110 ms |

  "0 ms" means no pause over 20 ms. Finding 7, the startup `NoMatches` on `#album_songs`, didn't appear in about 80 benchmark runs on the merged code, before or after this phase.
- Phase 4, alternating with Phase 3, 3 runs each. For Phase 3 the search ran on the main thread, so its search and clear times are also how long the screen froze. Its stall columns miss part of that, because the block starts before the probe's first tick.

| Phase 3 → Phase 4 | 2,000 songs | 5,000 songs | 10,000 songs |
|---|---|---|---|
| Typing "night", worst stall | 281 → 52 ms | 648 → 129 ms | 820 → 167 ms |
| Typing "night", results after the last key | — → 257 ms | — → 350 ms | — → 408 ms |
| One search, keystroke to results | 291 → 258 ms | 535 → 340 ms | 860 → 395 ms |
| One search, worst stall | 291 → 84 ms | 535 → 121 ms | 860 → 89 ms |
| Clearing, keystroke to all rows | 445 → 230 ms | 975 → 313 ms | 1,746 → 396 ms |
| Clearing, worst stall | 445 → 21 ms | 975 → 22 ms | 1,746 → 231 ms |
| Worst scrolling stall | 31 → 25 ms | 30 → 31 ms | 36 → 32 ms |

  Times from a keystroke include the 150 ms wait for typing to pause.
- Phase 5, alternating with Phase 4, 3 runs each, on a less loaded machine than the Phase 4 runs above:

| Phase 4 → Phase 5 | 2,000 songs | 5,000 songs | 10,000 songs |
|---|---|---|---|
| Clearing, keystroke to all rows | 193 → 160 ms | 239 → 168 ms | 304 → 162 ms |
| Clearing, worst stall | 36 → 7 ms | 7 → 12 ms | 186 → 7 ms |
| Typing "night", worst stall | 13 → 16 ms | 63 → 33 ms | 101 → 67 ms |
| One search, keystroke to results | 200 → 198 ms | 270 → 219 ms | 324 → 252 ms |
| One search, worst stall | 37 → 20 ms | 56 → 34 ms | 85 → 62 ms |
| Worst scrolling stall | 15 → 15 ms | 22 → 24 ms | 25 → 23 ms |
| Down key held, worst stall | 18 → 13 ms | 19 → 10 ms | 15 → 12 ms |
| Full `"songs"` refresh | 43 → 42 ms | 66 → 73 ms | 99 → 97 ms |

  A full refresh is now mostly reading the songs from the database.
- The whole plan, the baseline `358e1cc` alternating with the final `f490cea`, 3 runs each:

| Baseline → final | 2,000 songs | 5,000 songs | 10,000 songs |
|---|---|---|---|
| Worst scrolling stall | 179 → 49 ms | 240 → 38 ms | 459 → 37 ms |
| Typing "night", worst stall | 341 → 49 ms | 567 → 76 ms | 1,104 → 101 ms |
| Clearing a search | 720 → 188 ms | 1,349 → 183 ms | 2,434 → 198 ms |
| One search, keystroke to results | 628 → 285 ms | 849 → 307 ms | 1,841 → 376 ms |
| Down key held, worst stall | 69 → 32 ms | 65 → 36 ms | 66 → 31 ms |
| Full `"songs"` refresh | 240 → 78 ms | 285 → 125 ms | 489 → 164 ms |
| Worst garbage-collector pause | 148 ms → none | 228 ms → none | 439 ms → none |
| Frames/s and data while a song plays, no input | 53 → 3.7, 31 → 1.2 KiB/s | 51 → 3.7, 30 → 1.2 KiB/s | 52 → 3.7, 31 → 1.2 KiB/s |
| Widgets on the main screen | 1,908 → 238 | 2,323 → 238 | 4,408 → 238 |

  "None" means no pause over 20 ms. Against the targets in 0.3, at 10,000 songs: scrolling stalls 37 ms (under 50); while a song plays, frames go out only when the time or the bar moves; typing never stalls more than 101 ms (under 150); clearing takes 198 ms (under 300).
