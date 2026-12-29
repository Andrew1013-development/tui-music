"""
Song-list performance benchmark: the real TUIMusic app in a temp folder, N synthetic songs, fake audio.
Never touches the repo's database.db or config.toml. See docs/PERFORMANCE_PLAN.md for what it found.

    python scripts/bench_song_list.py [--songs 5000] [--per-album 12] [--steps 240]
                                      [--profile "scroll playing" | down] [--patch no-album-grid|gc-freeze|slow-ui ...]

It scrolls the songs table the way a mouse wheel does (one step per 1/60 s), idle and while a song plays,
while a 100 Hz probe timer records how late the event loop runs it: late ticks are stalls the user sees as
jitter. It also counts the garbage collector's pauses, the bytes each frame would send to the terminal
(headless runs skip that, so it renders them itself), and times a search keystroke, clearing the search,
a full "songs" refresh and held-down cursor keys. --patch applies one experiment, to measure what a fix buys.
"""
import argparse, asyncio, cProfile, io, os, pstats, shutil, sys, tempfile, time, traceback
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

parser = argparse.ArgumentParser()
parser.add_argument("--songs", type=int, default=5000)
parser.add_argument("--profile", default=None, help="scenario name to run under cProfile")
parser.add_argument("--steps", type=int, default=240)
parser.add_argument("--per-album", type=int, default=12, help="songs per album (albums are keyed by name and album artist)")
parser.add_argument("--patch", action="append", default=[], help="no-album-grid | gc-freeze | slow-ui")
args = parser.parse_args()

work = Path(tempfile.mkdtemp(prefix="tuimusic-perf-"))
os.chdir(work)
(work / "config.toml").write_text("[general]\nfirst_start = false\n")


class FakeAudio:
    """Stands in for AudioPlayback: reports a long song playing, its position moving in real time."""
    def __init__(self):
        self.playing = False
        self.active = False
        self._start = time.monotonic()
        self.loaded = None
    @property
    def current_time(self):
        return (time.monotonic() - self._start) % 600 if self.active else 0.0
    def play(self, path, position=0.0, paused=False):
        self.loaded, self.playing, self.active, self._start = path, not paused, True, time.monotonic() - position
    def pause(self): self.playing = False
    def resume(self): self.playing = True
    def stop(self): self.playing = self.active = False
    def seek(self, s): pass
    def set_volume(self, v): pass
    def toggle_loop(self, v): pass


import main as tuimusic_main  # after chdir: opens tuimusic.log here
from app.core.config import Configuration
from app.core.models import Song
from textual.widgets import DataTable

tuimusic_main.AudioPlayback = FakeAudio
import textual.app as _tapp
from textual._compositor import CompositorUpdate
OUT = {"bytes": 0, "writes": 0, "ms": 0.0}
_orig_display = _tapp.App._display
def _count_display(self, screen, renderable):
    # headless runs skip turning each frame into terminal output: do it here to count and time it
    if isinstance(renderable, CompositorUpdate) and not self._batch_count:
        t = time.perf_counter()
        seq = renderable.render_segments(self.console)
        OUT["ms"] += (time.perf_counter() - t) * 1000
        OUT["bytes"] += len(seq.encode("utf-8")); OUT["writes"] += 1
    return _orig_display(self, screen, renderable)
_tapp.App._display = _count_display


class _NoPresence:
    """Never touches Discord."""
    enabled = False
    def __getattr__(self, name): return lambda *a, **k: None


tuimusic_main.RichPresence = lambda cid, **kw: _NoPresence()


def seed(n):
    from app.core.database import Database
    db = Database("database.db")
    words = ["Blue", "Night", "River", "Echo", "Glass", "Summer", "Static", "Neon", "Ghost", "Paper", "Fire", "Motion"]
    with db._get_connection() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN")
        for i in range(n):
            k = i // args.per_album  # one album, one album artist
            a = words[k % 12] + " " + words[(k // 12) % 12]
            song = Song(title=f"{words[(i * 7) % 12]} {words[(i * 5) % 12]} {i}", artist=f"Artist {a}", album=f"Album {k}",
                        album_artist=f"Artist {a}", track_number=i % 12 + 1, plays=i % 37, completions=0,
                        duration=180.0 + i % 120, filepath=str(work / f"song{i}.mp3"), year=1990 + i % 35)
            db._insert_song(cur, song)
        conn.commit()


seed(args.songs)
if "no-album-grid" in args.patch:  # isolate the cost of mounting one widget group per album
    from app.ui.pages import albums
    albums.AlbumsGrid.compose = lambda self: iter(())
if "slow-ui" in args.patch:  # what the playback bar costs at 60 Hz: run it at 4 Hz instead
    from app.ui import main as ui_main
    ui_main.UPDATE_INTERVAL = 1 / 4
SHOWN = {}  # query -> when the app put in its rows, where it searches asynchronously (SongsView.show_rows)
from app.ui.pages.songs import SongsView
if hasattr(SongsView, "show_rows"):
    _show_rows = SongsView.show_rows
    def _timed_show_rows(self, query, *a, **k):
        result = _show_rows(self, query, *a, **k)
        if self.shown_query == query:
            SHOWN[query] = time.perf_counter()
        return result
    SongsView.show_rows = _timed_show_rows
cf = Configuration("config.toml")
cf.first_start = False
cf.library_path = str(work).replace("\\", "/")


import gc
GC = {"start": 0.0, "pauses": []}
def _gc_cb(phase, info):
    if phase == "start":
        GC["start"] = time.perf_counter()
    else:
        GC["pauses"].append(((time.perf_counter() - GC["start"]) * 1000, info["generation"]))
gc.callbacks.append(_gc_cb)


def gc_summary():
    big = [ms for ms, g in GC["pauses"] if ms > 20]
    gen2 = [ms for ms, g in GC["pauses"] if g == 2]
    GC["pauses"].clear()
    return f"gc: {len(big)} pauses >20ms (max {max(big, default=0):.0f} ms), gen2 runs {len(gen2)} (max {max(gen2, default=0):.0f} ms)"


def stats(lags):
    lags = sorted(lags)
    if not lags:
        return "no samples"
    p = lambda q: lags[min(len(lags) - 1, int(q * len(lags)))]
    stalls = sum(1 for x in lags if x > 50)
    return f"p50 {p(.5):6.1f} ms  p95 {p(.95):6.1f} ms  max {lags[-1]:7.1f} ms  stalls>50ms {stalls:3d}"


async def run():
    app = tuimusic_main.TUIMusic()
    results = {}
    async with app.run_test(size=(160, 50)) as pilot:
        for _ in range(200):
            if type(app.screen).__name__ == "MainScreen":
                break
            await pilot.pause(0.05)
        main = app.screen
        table = main.query_one("#songs_view", DataTable)
        await pilot.pause(0.5)
        if hasattr(main, "settle"):  # wait for the app's own startup freeze (MainScreen.settle), or it lands in a measurement
            for _ in range(100):
                if gc.get_freeze_count():
                    break
                await pilot.pause(0.05)
        results["rows"] = table.row_count
        results["widgets on screen"] = str(len(list(main.walk_children(with_self=False))))
        if "gc-freeze" in args.patch:  # move everything alive after startup out of the collector's reach
            gc.collect(); gc.freeze()
        results["gc objects tracked"] = str(len(gc.get_objects()))

        lags, probe_state = [], {"last": None, "on": False}
        PROBE = 0.01
        def probe():
            now = time.perf_counter()
            if probe_state["on"] and probe_state["last"] is not None:
                lags.append(max(0.0, (now - probe_state["last"] - PROBE) * 1000))
            probe_state["last"] = now
        app.set_interval(PROBE, probe)

        async def scroll(name, playing, steps=args.steps):
            table.scroll_to(y=0, animate=False)
            await pilot.pause(0.2)
            if playing and not app.ap.playing:
                table.move_cursor(row=0)
                table.action_select_cursor()
                await pilot.pause(0.3)
            if not playing and app.ap.playing:
                main.action_toggle_play()
                await pilot.pause(0.3)
            lags.clear(); probe_state["on"] = True; probe_state["last"] = None
            OUT["bytes"] = OUT["writes"] = 0; OUT["ms"] = 0.0; GC["pauses"].clear()
            prof = cProfile.Profile() if args.profile == name else None
            if prof: prof.enable()
            t0 = time.perf_counter()
            for i in range(steps):
                table._scroll_down_for_pointer(animate=False)  # what one mouse-wheel notch does
                await asyncio.sleep(1 / 60)
            await pilot.pause(0.1)
            wall = time.perf_counter() - t0
            if prof:
                prof.disable()
                s = io.StringIO(); pstats.Stats(prof, stream=s).sort_stats("tottime").print_stats(30); results["profile:" + name] = s.getvalue()
            probe_state["on"] = False
            results[name + " gc"] = gc_summary()
            results[name + " output"] = f"{OUT['bytes']/1024:8.0f} KiB in {OUT['writes']} writes = {OUT['bytes']/1024/steps:5.1f} KiB per scroll step, {OUT['bytes']/1024/wall:6.0f} KiB/s, encoding {OUT['ms']:.0f} ms"
            results[name] = f"{stats(lags)}  wall {wall:5.2f}s for {steps} steps (ideal {steps/60:4.2f}s)  scroll_y {table.scroll_y:.0f}"

        await scroll("scroll idle", playing=False)
        await scroll("scroll playing", playing=True)
        # playing, nobody touching anything: what the playback bar alone sends
        OUT["bytes"] = OUT["writes"] = 0; OUT["ms"] = 0.0; GC["pauses"].clear()
        await pilot.pause(3.0)
        results["playing, no input output"] = f"{OUT['bytes']/1024/3:6.1f} KiB/s in {OUT['writes']/3:5.1f} frames/s, encoding {OUT['ms']/3:.0f} ms/s"

        # one keystroke in the search box, then clearing it
        GC["pauses"].clear()
        search = main.query_one("#songs_search")
        async def until_shown(query):  # the app may search after a pause in typing, in a thread (SongsView.shown_query)
            for _ in range(2000):
                if getattr(table, "shown_query", query) == query:
                    return
                await pilot.pause(0.005)
        async def timed_search(query):  # until the rows show it, and the worst stall meanwhile
            lags.clear(); probe_state["on"] = True; probe_state["last"] = None
            SHOWN.pop(query, None)
            t0 = time.perf_counter(); search.value = query; await pilot.pause(); await until_shown(query)
            ms = (SHOWN.get(query, time.perf_counter()) - t0) * 1000
            probe_state["on"] = False
            return f"{ms:7.1f} ms, {table.row_count} rows, worst stall {max(lags, default=0):6.1f} ms"
        results["search 'nig'"] = await timed_search("nig")
        results["search cleared"] = await timed_search("")
        # typing "night" at 8 keys a second, as a person does
        lags.clear(); probe_state["on"] = True; probe_state["last"] = None
        SHOWN.pop("night", None)
        for i in range(1, 6):
            search.value = "night"[:i]; last_key = time.perf_counter()
            if i < 5:
                await asyncio.sleep(1 / 8)
        await until_shown("night")
        results["typing 'night'"] = f"{stats(lags)}  results {(SHOWN.get("night", time.perf_counter())-last_key)*1000:6.1f} ms after the last key"
        probe_state["on"] = False
        search.value = ""; await pilot.pause(); await until_shown("")

        # a full "songs" refresh, what an import or a playlist edit posts
        t0 = time.perf_counter(); table.songs = app.db.get_all_songs(); await pilot.pause(); results["songs refresh"] = f"{(time.perf_counter()-t0)*1000:7.1f} ms"
        t0 = time.perf_counter(); app.db.get_all_songs(); results["  of which get_all_songs"] = f"{(time.perf_counter()-t0)*1000:7.1f} ms"
        results["search+refresh gc"] = gc_summary()

        # cursor moves with the keyboard (Down held)
        table.focus(); await pilot.pause(0.1)
        GC["pauses"].clear()
        lags.clear(); probe_state["on"] = True; probe_state["last"] = None
        prof = cProfile.Profile() if args.profile == "down" else None
        if prof: prof.enable()
        t0 = time.perf_counter()
        for _ in range(60):  # key repeat at 30 Hz, without the pilot's per-widget idle wait
            table.action_cursor_down()
            await asyncio.sleep(1 / 30)
        if prof:
            prof.disable()
            s = io.StringIO(); pstats.Stats(prof, stream=s).sort_stats("cumulative").print_stats(50); results["profile:down"] = s.getvalue()
        results["60x Down key (playing)"] = f"{stats(lags)}  wall {time.perf_counter()-t0:5.2f}s"
        results["down gc"] = gc_summary()
        probe_state["on"] = False
        main.action_toggle_play() if app.ap.playing else None
        await pilot.pause(0.1)
    return results


t0 = time.perf_counter()
try:
    res = asyncio.run(run())
except Exception:  # e.g. the intermittent startup NoMatches on #album_songs (docs/PERFORMANCE_PLAN.md, finding 7)
    traceback.print_exc(file=sys.stdout)
    os.chdir(REPO)
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(1)
print(f"songs: {args.songs}  (total run {time.perf_counter()-t0:.1f}s)")
for k, v in res.items():
    if not k.startswith("profile:"):
        print(f"{k:28s} {v}")
for k, v in res.items():
    if k.startswith("profile:"):
        print("\n=====", k, "=====\n" + v)
os.chdir(REPO)
shutil.rmtree(work, ignore_errors=True)
