import asyncio
import dataclasses
import importlib
import logging
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import pytest
from textual.widgets import OptionList, TabbedContent

from app.core.config import Configuration
from app.core.models import Playlist
from app.core.textual.messages import AppExit, AppRestart, AppStart, DatabaseUpdate
from app.core.tracker import PlayCounted
from app.ui.first_setup import FirstSetupScreen
from app.ui.main import MainScreen


@pytest.fixture
def make_real_app(tmp_path, monkeypatch):
    """The real TUIMusic, run in tmp_path: it opens database.db, config.toml and tuimusic.log in the cwd."""
    monkeypatch.chdir(tmp_path)
    root_handlers = logging.root.handlers[:]
    main = importlib.import_module("main")  # its basicConfig(force=True) swaps the root handlers
    monkeypatch.setattr(main, "AudioPlayback", MagicMock)  # no audio device
    monkeypatch.setattr(main, "RichPresence", lambda client_id, **kwargs: MagicMock())  # never touch Discord
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    def _make(first_start: bool):
        Configuration("config.toml").first_start = first_start
        return main.TUIMusic()
    yield _make
    for h in logging.root.handlers:
        h.close()
    logging.root.handlers[:] = root_handlers


async def wait_for_screen(app, pilot, screen_class):
    for _ in range(60):  # 6 s, generous: building MainScreen takes under 1 s
        if isinstance(app.screen, screen_class):
            await pilot.pause()  # the screen is active before its widgets are composed
            return
        await pilot.pause(0.1)
    raise AssertionError(f"never reached {screen_class.__name__}, stuck on {type(app.screen).__name__}")


@pytest.mark.parametrize("first_start, first_screen", [(False, MainScreen), (True, FirstSetupScreen)])
async def test_startup_and_quit_have_no_fixed_wait(make_real_app, first_start, first_screen):
    app = make_real_app(first_start=first_start)
    sent = {}
    def record(message):  # not the time to the first screen, which is mostly MainScreen building itself
        if isinstance(message, (AppStart, AppExit)):
            sent.setdefault(type(message), time.monotonic())
    started = time.monotonic()
    async with app.run_test(size=(160, 50), message_hook=record) as pilot:
        await wait_for_screen(app, pilot, first_screen)
        assert sent[AppStart] - started < 1.0  # the loading screen hands off as soon as it mounts

        started = time.monotonic()
        await pilot.press("ctrl+q")  # through the exiting screen
        while app.return_code is None and time.monotonic() - started < 5:
            await asyncio.sleep(0.01)
        assert app.return_code == 0
        assert sent[AppExit] - started < 1.0


async def test_normal_start_builds_one_visible_main_screen(make_real_app, sample_song):
    app = make_real_app(first_start=False)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        assert sum(isinstance(s, MainScreen) for s in app.screen_stack) == 1

        app.db.add_song(sample_song)
        await app.mo.orchestrate(DatabaseUpdate("songs"))
        await pilot.pause()
        assert app.screen.query_one("#songs_view").row_count == 1  # the refresh reached the visible screen


async def test_finishing_setup_opens_main_screen_with_the_import(make_real_app, sample_song):
    app = make_real_app(first_start=True)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, FirstSetupScreen)
        app.db.add_song(sample_song)  # what the wizard's import step leaves behind

        await app.mo.orchestrate(AppRestart())
        await wait_for_screen(app, pilot, MainScreen)
        assert not any(isinstance(s, FirstSetupScreen) for s in app.screen_stack)
        assert app.screen.query_one("#songs_view").row_count == 1
        assert app.cf.first_start is False
        assert Configuration("config.toml").first_start is False  # saved, so the next launch skips the wizard


async def test_finishing_setup_unmounts_the_wizard_and_stops_its_audio(make_real_app, monkeypatch):
    teardowns = []
    class FakeSetupAudio(MagicMock):
        def teardown(self):
            teardowns.append(self)
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", FakeSetupAudio)
    app = make_real_app(first_start=True)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, FirstSetupScreen)
        wizard = app.screen

        await app.mo.orchestrate(AppRestart())
        await wait_for_screen(app, pilot, MainScreen)
        await pilot.pause()
        assert (wizard.is_attached, wizard.is_running) == (False, False)  # removed, so its timers stopped
        assert len(teardowns) == 1  # the background music stopped with it
        assert not any(isinstance(s, FirstSetupScreen) for s in app.screen_stack)


def add_songs(app, sample_song, titles):
    return {t: app.db.add_song(dataclasses.replace(sample_song, title=t, filepath=f"/{t}.mp3", plays=0)) for t in titles}


def highlighted(table):
    return table.ordered_rows[table.cursor_row].key.value


async def test_refresh_keeps_the_cursor_on_its_song(make_real_app, sample_song):
    app = make_real_app(first_start=False)
    ids = add_songs(app, sample_song, [f"song {i:03}" for i in range(100)])
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        table = app.screen.query_one("#songs_view")
        table.move_cursor(row=80)
        await pilot.pause()

        # a counted play updates the row in place
        app.db.increment_plays(ids["song 080"])
        await app.mo.orchestrate(DatabaseUpdate("songs", song_id=ids["song 080"]))
        assert highlighted(table) == str(ids["song 080"])
        assert table.get_cell(str(ids["song 080"]), "Plays") == 1

        # a rebuild that shifts the rows follows the song, and scrolls to it
        add_songs(app, sample_song, ["a new first song"])
        await app.mo.orchestrate(DatabaseUpdate("songs"))
        await pilot.pause()
        assert (table.cursor_row, highlighted(table)) == (81, str(ids["song 080"]))
        assert table.scroll_y <= 81 < table.scroll_y + table.size.height

        # the highlighted song is gone: back to the top
        app.db.delete_song("id", ids["song 080"])
        await app.mo.orchestrate(DatabaseUpdate("songs"))
        assert table.cursor_row == 0


async def test_search_after_a_counted_play_shows_the_new_count_and_starts_at_the_top(make_real_app, sample_song):
    app = make_real_app(first_start=False)
    ids = add_songs(app, sample_song, ["alpha", "bravo", "bravo two"])
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        table = app.screen.query_one("#songs_view")
        table.move_cursor(row=2)
        app.db.increment_plays(ids["bravo"])
        await app.mo.orchestrate(DatabaseUpdate("songs", song_id=ids["bravo"]))

        table.search_query = "bravo"
        await pilot.pause()
        assert table.get_cell(str(ids["bravo"]), "Plays") == 1
        assert table.cursor_row == 0


async def test_playlist_refresh_reaches_the_sidebar_and_its_song_table(make_real_app, sample_song):
    app = make_real_app(first_start=False)
    ids = add_songs(app, sample_song, ["one", "two", "three"])
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        first, second = (app.db.add_playlist(Playlist(name=n, description="", created=0)) for n in ("First", "Second"))
        for playlist_id in (first, second):
            for song_id in ids.values():
                app.db.add_song_to_playlist(song_id, playlist_id)
        await app.mo.orchestrate(DatabaseUpdate("playlists"))
        await pilot.pause()
        options = app.screen.query_one("#playlists_sidebar OptionList", OptionList)
        assert [o.prompt for o in options.options] == ["First", "Second"]

        details = app.screen.query_one("#playlists_details")
        table = details.query_one("#playlist_songs")
        details.update_playlist(app.db.get_playlist(first))
        table.move_cursor(row=2)
        app.db.increment_plays(ids["three"])
        await app.mo.orchestrate(DatabaseUpdate("songs", song_id=ids["three"]))
        assert table.get_cell(str(ids["three"]), "Plays") == 1
        details.update_playlist(app.db.get_playlist(first))
        assert table.cursor_row == 2  # same playlist: stay
        details.update_playlist(app.db.get_playlist(second))
        assert table.cursor_row == 0  # another playlist sharing the song: start at the top


async def test_playing_counts_at_the_threshold_and_updates_the_visible_row(make_real_app, sample_song, monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("app.ui.main.monotonic", lambda: clock.now)
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = SimpleNamespace(current_time=0.0, playing=False, active=False, play=lambda path: None, set_volume=lambda v: None)
    song_id = app.db.add_song(dataclasses.replace(sample_song, duration=100.0, plays=0, completions=0))

    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        main, table = app.screen, app.screen.query_one("#songs_view")

        async def counting_done():
            # not every worker: the folder tree's loader never finishes
            for worker in [w for w in app.workers if w.name == "count_event"]:
                await worker.wait()

        async def tick(now, position, playing=True, active=True):
            clock.now, app.ap.current_time, app.ap.playing, app.ap.active = now, position, playing, active
            main.track_playback()
            await counting_done()
            await pilot.pause()
            song = app.db.get_song(song_id)
            assert table.get_cell(str(song_id), "Plays") == song.plays
            return song.plays, song.completions

        app.ap.playing = app.ap.active = True
        table.action_select_cursor()
        await pilot.pause()
        assert await tick(0, 0) == (0, 0)
        assert await tick(49, 49) == (0, 0)
        assert await tick(50, 50) == (1, 0)
        assert await tick(100, 0, playing=False, active=False) == (1, 1)
        assert await tick(200, 0, playing=False, active=False) == (1, 1)

        # a song removed while it plays must not crash the app
        main.tracker.start(song_id, 100.0)
        app.db.delete_song("id", song_id)
        main.count_event(PlayCounted(song_id))
        await counting_done()
        assert app.is_running


async def test_listening_time_is_saved_on_song_change_and_shown_in_statistics(make_real_app, sample_song, monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("app.ui.main.monotonic", lambda: clock.now)
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = SimpleNamespace(current_time=0.0, playing=False, active=False, play=lambda path: None, set_volume=lambda v: None)
    for title in ("A", "B"):
        app.db.add_song(dataclasses.replace(sample_song, title=title, filepath=f"{sample_song.filepath}.{title}", duration=100.0))

    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        main, table = app.screen, app.screen.query_one("#songs_view")

        async def saved():
            for worker in [w for w in app.workers if w.name == "count_event"]:
                await worker.wait()
            return app.db.listened

        async def tick(now, position):
            clock.now, app.ap.current_time = now, position
            main.track_playback()
            await pilot.pause()

        app.ap.playing = app.ap.active = True
        table.move_cursor(row=0)
        table.action_select_cursor()
        await pilot.pause()
        await tick(0, 0)
        await tick(20, 20)
        assert await saved() == 0.0  # under 30 s: not saved yet

        app.ap.current_time = 0.0  # a new song loads at the start, as the real player does
        table.move_cursor(row=1)
        table.action_select_cursor()  # the next song saves A's 20 s first
        await pilot.pause()
        assert await saved() == 20.0
        await tick(25, 0)
        await tick(35, 10)

        main.query_one(TabbedContent).active = "statistics"
        await pilot.pause()
        assert str(main.query_one("#listen_time").content) == "Listening time: 20 seconds"  # B's 10 s are still unsaved


async def test_discord_presence_changes_only_on_pause_resume_loop_and_end(make_real_app, sample_song, monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("app.ui.main.monotonic", lambda: clock.now)
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = SimpleNamespace(
        current_time=0.0, playing=False, active=False, play=lambda path: None, set_volume=lambda v: None,
        pause=lambda: setattr(app.ap, "playing", False), resume=lambda: setattr(app.ap, "playing", True),
    )
    song_id = app.db.add_song(dataclasses.replace(sample_song, duration=100.0))

    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        main, table = app.screen, app.screen.query_one("#songs_view")

        async def tick(now, position, active=True):
            clock.now, app.ap.current_time, app.ap.active = now, position, active
            main.track_playback()
            main.update_ui()  # the 60 Hz progress refresh, which must not reach Discord
            await pilot.pause()

        app.ap.playing = app.ap.active = True
        table.action_select_cursor()
        await pilot.pause()
        app.rp.reset_mock()  # selecting sends update(song), covered by the songs view tests

        await tick(0, 0)
        await tick(10, 10)
        assert app.rp.method_calls == []
        main.action_toggle_play()
        main.action_toggle_play()
        assert app.rp.method_calls == [call.pause(10), call.resume(10)]

        app.rp.reset_mock()
        await tick(110, 1)  # looped: the position wrapped back near the start
        assert app.rp.method_calls == [call.seek(1)]

        app.rp.reset_mock()
        app.ap.playing = False
        await tick(210, 0, active=False)  # the song ended
        assert app.rp.method_calls == [call.stop()]


@pytest.mark.parametrize("enabled", [False, True])
async def test_discord_presence_starts_only_when_the_setting_is_on(tmp_path, monkeypatch, enabled):
    monkeypatch.chdir(tmp_path)
    root_handlers = logging.root.handlers[:]
    main = importlib.import_module("main")
    monkeypatch.setattr(main, "AudioPlayback", MagicMock)
    made = []
    monkeypatch.setattr(main, "RichPresence", lambda client_id, **kwargs: made.append(kwargs) or MagicMock())
    try:
        cf = Configuration("config.toml")
        cf.first_start, cf.rich_presence = False, enabled
        main.TUIMusic()
        assert made == [{"enabled": enabled}]
    finally:
        for h in logging.root.handlers:
            h.close()
        logging.root.handlers[:] = root_handlers
