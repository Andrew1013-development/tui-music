import asyncio
import dataclasses
import importlib
import logging
import math
import random
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import pytest
from textual.widgets import OptionList, TabbedContent

from app.core.config import Configuration
from app.core.helpers import format_time
from app.core.models import Playlist
from app.core.shuffle import NEVER_REPEAT, TRUE_RANDOM, Shuffler
from app.core.textual.messages import AppExit, AppRestart, AppStart, DatabaseUpdate
from app.core.tracker import Completed, Listened, PlayCounted
from app.ui.first_setup import FirstSetupScreen
from app.ui.main import MainScreen
from app.ui.modals import ResetModal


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


async def test_loop_and_logging_level_apply_at_launch(make_real_app):
    cf = Configuration("config.toml")
    cf.loop, cf.logging_level = True, logging.WARNING
    app = make_real_app(first_start=False)
    assert logging.root.level == logging.WARNING  # read with the config, before the first screen
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        app.ap.toggle_loop.assert_called_with(True)  # the player loops, not only the label
        assert str(app.screen.query_one("#loop").content) == "Loop: on"


@pytest.mark.parametrize("level", ["loud", -1.5])
def test_a_bad_logging_level_in_config_does_not_stop_the_app_and_logs_at_info(make_real_app, level):
    Configuration("config.toml").logging_level = level  # edited by hand
    logging.root.setLevel(logging.DEBUG)
    make_real_app(first_start=False)
    assert logging.root.level == logging.INFO


def test_urllib3_logs_only_warnings_when_the_log_is_at_debug(make_real_app):
    # every lyrics, scrobble and MusicBrainz request logged its connection and its response at DEBUG
    Configuration("config.toml").logging_level = logging.DEBUG
    make_real_app(first_start=False)
    assert logging.root.level == logging.DEBUG
    urllib3 = logging.getLogger("urllib3")
    assert not urllib3.isEnabledFor(logging.INFO) and urllib3.isEnabledFor(logging.WARNING)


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


async def setup_workers_done(app, pilot):
    for worker in [w for w in app.workers if w.group in ("scan", "import")]:  # not the folder tree's loader, which never finishes
        await worker.wait()
    await pilot.pause()


async def reset_from_settings(app, pilot):
    """Settings tab, Reset, then confirm in the ResetModal."""
    app.screen.query_one(TabbedContent).active = "settings"
    await pilot.pause()
    app.screen.query_one("#reset-button").scroll_visible(animate=False)
    await pilot.pause()
    await pilot.click("#reset-button")
    await wait_for_screen(app, pilot, ResetModal)
    await pilot.click("#confirm-reset")
    await wait_for_screen(app, pilot, FirstSetupScreen)


async def test_confirmed_reset_opens_a_fresh_wizard(make_real_app, sample_song):
    app = make_real_app(first_start=False)
    app.cf.theme = "tokyo-night"
    app.db.add_song(sample_song)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        old_main = app.screen
        assert app.theme == "tokyo-night"
        app.ap.playing = True  # a song is playing

        await reset_from_settings(app, pilot)
        await pilot.pause()
        wizard = app.screen
        assert str(wizard.query_one("#setup-progress").content) == "Setup - 1 of 7"
        assert app.ap.stop.call_count == 1
        assert app.cf.first_start is True
        assert Configuration("config.toml").first_start is True  # saved, so quitting now reopens setup
        assert app.theme == "textual-dark"
        assert app.db.get_all_songs() == []
        assert wizard.query_one("#existing-library").display is False  # purged before the wizard counted the library
        assert (old_main.is_attached, old_main.is_running) == (False, False)  # its stale settings and timers went with it
        assert sum(isinstance(s, MainScreen) for s in app.screen_stack) == 0


async def test_finishing_after_reset_shows_the_new_import(make_real_app, sample_song, tmp_path):
    folder = tmp_path / "new library"
    folder.mkdir()
    for name in ("one.mp3", "two.mp3"):
        (folder / name).write_bytes(b"")
    app = make_real_app(first_start=False)
    app.db.add_song(sample_song)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        old_main = app.screen
        await reset_from_settings(app, pilot)
        wizard = app.screen

        for _ in range(2):
            await pilot.click("#next_button")
            await pilot.pause(0.3)  # Button ignores clicks during its 0.2 s "-active" effect
        path_box = wizard.query_one("#library-path")
        path_box.value = str(folder)
        path_box.focus()
        await pilot.press("enter")
        await pilot.pause()
        assert app.cf.library_path == str(folder)
        for _ in range(3):
            await pilot.click("#next_button")
            await pilot.pause(0.3)
        assert wizard.PAGE_IDS[wizard.cur_page] == "library-scanning"
        await setup_workers_done(app, pilot)
        await pilot.click("#start-scan")
        await setup_workers_done(app, pilot)
        assert str(wizard.query_one("#title").content) == "Imported 2 new songs."

        await app.mo.orchestrate(AppRestart())
        await wait_for_screen(app, pilot, MainScreen)
        main = app.screen
        assert [s for s in app.screen_stack if isinstance(s, MainScreen)] == [main]
        assert main.query_one("#songs_view").row_count == 2
        assert main.query_one("#library_path").value == str(folder)  # Settings shows the folder setup picked, so its Import uses it
        assert main is not old_main
        assert app.cf.first_start is False


async def tab_to(app, pilot, selector):
    """Move focus with Tab only, as a keyboard user would."""
    target = app.screen.query_one(selector)
    for _ in range(40):
        if app.focused is target:
            return
        await pilot.press("tab")
    raise AssertionError(f"Tab never reached {selector}; focus is on {app.focused!r}")


async def press_next(app, pilot, times=1):
    await tab_to(app, pilot, "#next_button")
    for _ in range(times):
        await pilot.press("enter")
        await pilot.pause(0.3)  # Button ignores enter, like a click, during its 0.2 s "-active" effect


async def test_wizard_can_be_finished_with_keyboard_only(make_real_app, tmp_path):
    folder = tmp_path / "keyboard library"
    folder.mkdir()
    for name in ("one.mp3", "two.mp3"):
        (folder / name).write_bytes(b"")
    app = make_real_app(first_start=True)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, FirstSetupScreen)
        wizard = app.screen
        await press_next(app, pilot, times=2)
        assert wizard.PAGE_IDS[wizard.cur_page] == "library-selection"

        await tab_to(app, pilot, "#library-path")
        await pilot.press("end", "ctrl+u", *str(folder), "enter")
        await pilot.pause()
        assert app.cf.library_path == str(folder)

        await press_next(app, pilot, times=3)
        assert wizard.PAGE_IDS[wizard.cur_page] == "library-scanning"
        await setup_workers_done(app, pilot)
        await tab_to(app, pilot, "#start-scan")
        await pilot.press("enter")
        await setup_workers_done(app, pilot)
        assert str(wizard.query_one("#title").content) == "Imported 2 new songs."

        await press_next(app, pilot)
        assert wizard.PAGE_IDS[wizard.cur_page] == "setup-finished"
        await tab_to(app, pilot, "#restart-button")
        await pilot.press("enter")
        await wait_for_screen(app, pilot, MainScreen)
        assert app.screen.query_one("#songs_view").row_count == 2
        assert Configuration("config.toml").first_start is False


async def test_reset_shows_default_choices_in_setup_and_setup_choices_in_settings(make_real_app, sample_song, tmp_path):
    folder = tmp_path / "after reset"
    folder.mkdir()
    Configuration("config.toml").remember = False
    Configuration("config.toml").lrc = True
    app = make_real_app(first_start=False)
    app.db.add_song(sample_song)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        assert (app.screen.query_one("#remember").value, app.screen.query_one("#lrc").value) == (False, True)

        await reset_from_settings(app, pilot)
        wizard = app.screen
        assert wizard.query_one("#remember").value is True  # the wizard's pages read the reset config
        assert wizard.query_one("#lrc").value is False
        await press_next(app, pilot, times=2)
        await tab_to(app, pilot, "#library-path")  # Reset restored the default ~/Music, which may not exist
        await pilot.press("end", "ctrl+u", *str(folder), "enter")
        await press_next(app, pilot)
        assert wizard.PAGE_IDS[wizard.cur_page] == "playback-settings"
        wizard.query_one("#resume").toggle()  # a choice made in setup
        await pilot.pause()
        assert app.cf.resume is False

        await app.mo.orchestrate(AppRestart())
        await wait_for_screen(app, pilot, MainScreen)
        main = app.screen
        assert main.query_one("#remember").value is True  # defaults, not the values from before Reset
        assert main.query_one("#lrc").value is False
        assert main.query_one("#resume").value is False  # and the choice made in setup
        saved = Configuration("config.toml")
        assert (saved.remember, saved.lrc, saved.resume) == (True, False, False)


async def test_the_loaded_library_is_frozen_out_of_the_collectors_walk_and_again_after_an_import(make_real_app, sample_song, monkeypatch):
    # a full collection walks every live object: with a big library, a freeze of 100 ms or more
    frozen = []
    def record(thaw=True):
        main = app.get_screen("main")
        frozen.append((main.query_one("#songs_view").row_count, len(main.query("AlbumsWidget")), thaw))
    monkeypatch.setattr("app.ui.main.freeze_long_lived", record)
    app = make_real_app(first_start=False)
    app.db.add_song(sample_song)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        await pilot.pause(0.5)  # SETTLE_DELAY after the last build
        assert frozen == [(1, 0, True)]  # once, with the songs built; the albums grid waits for its tab

        app.db.add_song(dataclasses.replace(sample_song, title="Second", album="Another", filepath="/second.mp3"))
        await app.mo.orchestrate(DatabaseUpdate("all"))  # what an import posts
        await pilot.pause(0.5)
        assert frozen == [(1, 0, True), (2, 0, True)]

        app.screen.query_one(TabbedContent).active = "albums"
        await pilot.pause(0.5)
        # and after the albums grid is built: it only added widgets, so what is frozen can stay frozen
        assert frozen[2:] == [(2, 2, False)]

        app.db.add_song(dataclasses.replace(sample_song, title="Third", album="Third Album", filepath="/third.mp3"))
        await app.mo.orchestrate(DatabaseUpdate("albums"))
        await pilot.pause(0.5)
        assert frozen[3:] == [(2, 3, True)]  # a rebuild drops frozen widgets, which only a thaw lets go


async def test_each_tab_is_laid_out_before_its_first_visit(make_real_app, sample_song):
    # a tab's first layout sizes each widget in it for the first time, and each first size asks for another pass of the
    # whole screen: 100-300 ms on the first visit to Settings or About, unless it was already done at startup
    app = make_real_app(first_start=False)
    app.db.add_song(sample_song)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        await pilot.pause(0.5)
        main = app.screen
        tabs = main.query_one(TabbedContent)
        focused = app.focused
        assert tabs.active == "songs"  # what the user sees is unchanged
        assert not main.query("AlbumsWidget")  # the albums grid still waits for its tab
        for tab in ("artists", "playlists", "folders", "settings", "about", "statistics"):
            pane = main.query_one(f"TabPane#{tab}")
            sizes = {widget: widget.virtual_size for widget in pane.walk_children(with_self=True)}
            tabs.active = tab
            await pilot.pause(0.2)
            assert {widget: widget.virtual_size for widget in sizes} == sizes, tab  # the first visit resized nothing
        tabs.active = "songs"
        await pilot.pause()
        assert app.focused is focused


def add_songs(app, sample_song, titles):
    return {t: app.db.add_song(dataclasses.replace(sample_song, title=t, filepath=f"/{t}.mp3", plays=0)) for t in titles}


def highlighted(table):
    return str(table.cursor_song.id)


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
        for _ in range(50):  # scoring runs in a thread worker
            if table.shown_query == "bravo":
                break
            await pilot.pause(0.02)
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
    app.ap = SimpleNamespace(current_time=0.0, playing=False, active=False, play=lambda path, position=0.0, paused=False: None, set_volume=lambda v: None, toggle_loop=lambda enabled: None)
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
        main.count_event = MagicMock(wraps=main.count_event)
        assert await tick(0, 0) == (0, 0)
        main.count_event.assert_not_called()  # a pass starting has nothing to save
        assert await tick(49, 49) == (0, 0)
        assert await tick(50, 50) == (1, 0)
        assert await tick(100, 0, playing=False, active=False) == (1, 1)
        assert await tick(200, 0, playing=False, active=False) == (1, 1)

        # a song removed while it plays must not crash the app
        main.tracker.start(song_id, 100.0)
        app.db.delete_song("id", song_id)
        main.count_event(PlayCounted(song_id, 0.0))
        await counting_done()
        assert app.is_running


async def test_listening_time_is_saved_on_song_change_and_shown_in_statistics(make_real_app, sample_song, monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("app.ui.main.monotonic", lambda: clock.now)
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = SimpleNamespace(current_time=0.0, playing=False, active=False, play=lambda path, position=0.0, paused=False: None, set_volume=lambda v: None, toggle_loop=lambda enabled: None)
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
        current_time=0.0, playing=False, active=False, play=lambda path, position=0.0, paused=False: None, set_volume=lambda v: None, toggle_loop=lambda enabled: None,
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


def fake_player():
    """Stands in for AudioPlayback: records each play(path, position, paused) and reports the state a test sets."""
    ap = SimpleNamespace(current_time=0.0, playing=False, active=False, plays=[], set_volume=lambda v: None, toggle_loop=lambda enabled: None)
    def play(path, position=0.0, paused=False):
        ap.plays.append((path, position, paused))
        # rounded down to a whole frame, as just_playback seeks
        ap.current_time, ap.playing, ap.active = math.floor(position * 44100) / 44100, not paused, True
    def seek(delta):
        if ap.active:
            ap.current_time = max(ap.current_time + delta, 0.0)
    ap.play, ap.seek = play, seek
    return ap


async def quit_app(app, pilot):
    await pilot.press("ctrl+q")  # through the exiting screen, as a user quits
    started = time.monotonic()
    while app.return_code is None and time.monotonic() - started < 5:
        await asyncio.sleep(0.01)
    assert app.return_code == 0


@pytest.mark.parametrize("resume", [False, True])
async def test_launch_brings_back_the_song_and_position_from_the_last_quit(make_real_app, sample_song, monkeypatch, resume):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    ids = add_songs(app, dataclasses.replace(sample_song, duration=200.0), ["A", "B", "C"])
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        table = app.screen.query_one("#songs_view")
        table.move_cursor(row=table.get_row_index(str(ids["B"])))
        table.action_select_cursor()
        await pilot.pause()
        app.ap.current_time = 83.5
        await quit_app(app, pilot)
    saved = Configuration("config.toml")
    assert (saved.last_song_id, saved.last_position) == (ids["B"], 83.5)

    app = make_real_app(first_start=False)
    app.cf.resume = resume
    app.ap = fake_player()
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        await pilot.pause()
        main = app.screen
        assert app.ap.plays == [("/B.mp3", 83.5, not resume)]  # paused there unless resume is on
        assert highlighted(main.query_one("#songs_view")) == str(ids["B"])  # F2 goes on from it
        assert str(main.query_one("#song_name").content) == "B"
        assert str(main.query_one("#song_playtime").content) == format_time(83.5)


async def test_a_restored_song_counts_no_play_by_itself(make_real_app, sample_song, monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("app.ui.main.monotonic", lambda: clock.now)
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    song_id = app.db.add_song(dataclasses.replace(sample_song, duration=100.0, plays=0, completions=0))
    app.cf.save_session(song_id, 60.0)
    app.cf.resume = False
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        await pilot.pause()
        main = app.screen

        async def tick(now, position):
            clock.now, app.ap.current_time = now, position
            main.track_playback()
            for worker in [w for w in app.workers if w.name == "count_event"]:
                await worker.wait()

        for now in range(0, 600, 10):  # ten minutes, paused where the last session ended
            await tick(now, 60.0)
        assert (app.db.get_song(song_id).plays, app.db.listened) == (0, 0.0)

        app.ap.playing = True  # Space: 40 s to the end is under the 50 s a play needs
        for second in range(0, 41, 10):
            await tick(600 + second, 60.0 + second)
        app.ap.playing = app.ap.active = False
        await tick(645, 0.0)
        assert (app.db.get_song(song_id).plays, app.db.listened) == (0, 40.0)


async def test_a_restored_position_the_player_rounds_down_is_not_a_loop(make_real_app, sample_song, monkeypatch):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    song_id = app.db.add_song(sample_song)
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        main = app.screen
        main.count_event = MagicMock()
        main.query_one("#songs_view").play_song(app.db.get_song(song_id), 14955 / 44100, paused=True)  # comes back as frame 14954
        main.track_playback()
        main.count_event.assert_not_called()


@pytest.mark.parametrize("action", ["action_rewind", "action_fast_forward"])
async def test_a_seek_just_after_a_loop_does_not_hide_the_new_pass(make_real_app, sample_song, monkeypatch, action):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("app.ui.main.monotonic", lambda: clock.now)
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    song_id = app.db.add_song(dataclasses.replace(sample_song, duration=100.0))
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        main, table = app.screen, app.screen.query_one("#songs_view")
        table.action_select_cursor()
        await pilot.pause()
        main.count_event = MagicMock()

        def play_on(seconds):
            clock.now, app.ap.current_time = clock.now + seconds, app.ap.current_time + seconds
            main.track_playback()
        play_on(0)
        play_on(99)
        clock.now, app.ap.current_time = 100.1, 0.1  # looped, and no tick has seen it
        getattr(table, action)()
        play_on(60)
        counted = [c.args[0] for c in main.count_event.call_args_list if not isinstance(c.args[0], Listened)]
        assert counted == [PlayCounted(song_id, 0.0), Completed(song_id), PlayCounted(song_id, 0.0)]


@pytest.mark.parametrize("action", ["action_rewind", "action_fast_forward"])
async def test_a_seek_just_after_a_song_ends_leaves_the_next_one_at_its_start(make_real_app, sample_song, monkeypatch, action):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    ids = add_songs(app, sample_song, ["A", "B"])
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        table = app.screen.query_one("#songs_view")
        table.move_cursor(row=0)
        table.action_select_cursor()
        await pilot.pause()

        app.ap.playing, app.ap.active, app.ap.current_time = False, False, 0.0  # A ended, and no tick has seen it
        getattr(table, action)()
        assert [path for path, _, _ in app.ap.plays] == ["/A.mp3"]
        await end_song(app, pilot)  # the next tick
        assert [path for path, _, _ in app.ap.plays] == ["/A.mp3", "/B.mp3"]
        assert app.ap.current_time == 0.0
        assert app.db.get_song(ids["A"]).completions == 1


async def test_a_song_that_starts_and_ends_in_one_tick_still_counts_and_moves_on(make_real_app, sample_song, monkeypatch):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    ids = add_songs(app, sample_song, ["A", "B"])
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        main = app.screen
        main.query_one("#songs_view").move_cursor(row=0)
        main.count_event = MagicMock()
        main.tracker.start(ids["A"], 5.0)
        app.ap.playing, app.ap.active = True, False  # it ended while the tick was reading the player
        main.track_playback()
        assert [c.args[0] for c in main.count_event.call_args_list] == [PlayCounted(ids["A"], 0.0), Completed(ids["A"])]
        await pilot.pause()
        assert [path for path, _, _ in app.ap.plays] == ["/B.mp3"]


async def test_with_remember_off_launch_starts_fresh_and_quit_forgets(make_real_app, sample_song):
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    song_id = app.db.add_song(sample_song)
    app.cf.save_session(song_id, 30.0)
    app.cf.remember = False
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        await pilot.pause()
        assert app.ap.plays == []
        assert str(app.screen.query_one("#song_name").content) == "----"
        await quit_app(app, pilot)
    assert Configuration("config.toml").last_song_id == 0


@pytest.mark.parametrize("song_id, position", [(999, 30.0), ("one", 30.0), (1, "half way"), (1, -5.0)])
async def test_a_song_removed_since_the_last_quit_or_a_bad_session_is_not_restored(make_real_app, sample_song, song_id, position):
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    app.db.add_song(sample_song)  # id 1
    app.cf.save_session(song_id, position)  # 999: removed since; the rest: config.toml edited by hand
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        await pilot.pause()
        assert app.ap.plays == [] and app.is_running


async def test_without_shuffle_f2_and_f1_move_one_row(make_real_app, sample_song, monkeypatch):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    add_songs(app, sample_song, ["A", "B", "C"])
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        table = app.screen.query_one("#songs_view")
        table.move_cursor(row=0)
        table.action_select_cursor()
        await pilot.pause()
        for key in ("f2", "f2", "f1"):
            await pilot.press(key)
            await pilot.pause()
        assert [path for path, _, _ in app.ap.plays] == ["/A.mp3", "/B.mp3", "/C.mp3", "/B.mp3"]


async def test_with_shuffle_on_f2_picks_by_the_chosen_algorithm_and_f1_goes_back(make_real_app, sample_song, monkeypatch):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    titles = ["A", "B", "C", "D", "E"]
    add_songs(app, sample_song, titles)
    app.cf.shuffle, app.cf.shuffle_algorithm = True, NEVER_REPEAT
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        main, table = app.screen, app.screen.query_one("#songs_view")
        main.shuffler = MagicMock(wraps=Shuffler(random.Random(5)))
        table.move_cursor(row=0)
        table.action_select_cursor()
        await pilot.pause()
        for _ in range(4):
            await pilot.press("f2")
            await pilot.pause()
        played = [path for path, _, _ in app.ap.plays]
        assert sorted(played) == [f"/{t}.mp3" for t in titles]  # never repeat: each once
        assert app.db.get_song(int(highlighted(table))).filepath == played[-1]  # the cursor follows
        assert {c.args[1] for c in main.shuffler.next.call_args_list} == {NEVER_REPEAT}

        await pilot.press("f1")
        await pilot.pause()
        assert app.ap.plays[-1][0] == played[-2]

        app.cf.shuffle_algorithm = TRUE_RANDOM  # as Settings would: the next press uses it
        await pilot.press("f2")
        await pilot.pause()
        assert main.shuffler.next.call_args.args[1] == TRUE_RANDOM


async def end_song(app, pilot):
    """The song plays to its end with loop off: the player goes inactive, and the next tick sees it."""
    app.ap.playing = app.ap.active = False
    app.screen.track_playback()
    for worker in [w for w in app.workers if w.name == "count_event"]:
        await worker.wait()
    await pilot.pause()  # the next song starts from the row selection


async def test_a_song_that_ends_starts_the_next_row(make_real_app, sample_song, monkeypatch):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    ids = add_songs(app, sample_song, ["A", "B", "C"])
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        table = app.screen.query_one("#songs_view")
        table.move_cursor(row=0)
        table.action_select_cursor()
        await pilot.pause()
        app.rp.reset_mock()

        await end_song(app, pilot)
        assert [path for path, _, _ in app.ap.plays] == ["/A.mp3", "/B.mp3"]
        assert highlighted(table) == str(ids["B"])
        assert app.rp.update.call_args.args[0].title == "B"
        assert call.stop() not in app.rp.method_calls  # Discord goes straight to B, with no blank between
        assert app.db.get_song(ids["A"]).completions == 1


async def test_with_shuffle_off_playback_stops_after_the_last_row(make_real_app, sample_song, monkeypatch):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    add_songs(app, sample_song, ["A", "B", "C"])
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        table = app.screen.query_one("#songs_view")
        table.move_cursor(row=table.row_count - 1)
        table.action_select_cursor()
        await pilot.pause()
        app.rp.reset_mock()

        await end_song(app, pilot)
        assert [path for path, _, _ in app.ap.plays] == ["/C.mp3"]  # not again, as F2 on the last row would
        assert app.rp.method_calls == [call.stop()]


async def test_with_shuffle_on_a_song_that_ends_starts_the_shufflers_pick(make_real_app, sample_song, monkeypatch):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    titles = ["A", "B", "C", "D", "E"]
    title_of = {song_id: title for title, song_id in add_songs(app, sample_song, titles).items()}
    app.cf.shuffle, app.cf.shuffle_algorithm = True, NEVER_REPEAT
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        main, table = app.screen, app.screen.query_one("#songs_view")
        shuffler, picks = Shuffler(random.Random(5)), []
        def pick(songs, algorithm):
            picks.append(shuffler.next(songs, algorithm))
            return picks[-1]
        main.shuffler = MagicMock(wraps=shuffler, **{"next.side_effect": pick})
        table.move_cursor(row=table.row_count - 1)  # the last row stops playback only with shuffle off
        table.action_select_cursor()
        await pilot.pause()

        for _ in range(4):
            await end_song(app, pilot)
        played = [path for path, _, _ in app.ap.plays]
        assert played[1:] == [f"/{title_of[song_id]}.mp3" for song_id in picks]
        assert sorted(played) == [f"/{t}.mp3" for t in titles]  # never repeat: each once
        assert app.db.get_song(int(highlighted(table))).filepath == played[-1]  # the cursor follows

        await end_song(app, pilot)  # every song played: shuffle starts a new pass rather than stopping
        assert len(app.ap.plays) == 6


async def test_with_loop_on_a_song_that_ends_plays_again_and_the_next_does_not_start(make_real_app, sample_song, monkeypatch):
    monkeypatch.setattr("app.ui.pages.songs.LRC.get_lyrics", lambda *args: "")
    app = make_real_app(first_start=False)
    app.ap = fake_player()
    ids = add_songs(app, sample_song, ["A", "B"])
    app.cf.loop = True
    async with app.run_test(size=(160, 50)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        main, table = app.screen, app.screen.query_one("#songs_view")
        table.move_cursor(row=0)
        table.action_select_cursor()
        await pilot.pause()

        app.ap.current_time = 50.0
        main.track_playback()
        app.ap.current_time = 0.5  # the looping player is back at the start, and still active
        main.track_playback()
        for worker in [w for w in app.workers if w.name == "count_event"]:
            await worker.wait()
        await pilot.pause()
        assert app.db.get_song(ids["A"]).completions == 1  # the pass ended
        assert [path for path, _, _ in app.ap.plays] == ["/A.mp3"]
        assert highlighted(table) == str(ids["A"])


async def test_every_album_is_shown_whole_however_many_there_are(make_real_app, sample_song):
    # the grid's rows shared the page's height: with 98 albums at 150x30 each album got a line or none
    app = make_real_app(first_start=False)
    for i in range(40):  # 8 rows of 5
        app.db.add_song(dataclasses.replace(sample_song, title=f"Song {i}", album=f"Album {i:02}", filepath=f"/{i}.mp3"))
    async with app.run_test(size=(80, 24)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        app.screen.query_one(TabbedContent).active = "albums"
        await pilot.pause(0.5)
        widgets = list(app.screen.query("AlbumsWidget"))
        assert len(widgets) == 40
        assert {widget.size.height for widget in widgets} == {4}  # the colour, name, artist and year
        page = app.screen.query_one("AlbumsPage")
        assert page.max_scroll_y > 0  # the rest of the albums scroll into view

        grid = app.screen.query_one("AlbumsGrid")
        grid.focus()
        for _ in range(7):
            await pilot.press("down")
        await pilot.pause(0.2)
        last_row = widgets[35]
        assert app.focused is last_row
        assert page.region.contains_region(last_row.region)  # focus scrolls it into view


async def test_the_albums_grid_builds_when_its_tab_opens_even_if_textual_loses_its_show_event(make_real_app, sample_song, monkeypatch):
    # Textual sends Show only to widgets that were not in the last layout's map, and a read of any widget's position can
    # rebuild that map on the side: a tab opened just then gets no Show. The tabs laid out at startup made that common.
    async def lost(self):
        pass
    monkeypatch.setattr("app.ui.pages.albums.AlbumsGrid.on_show", lost)
    app = make_real_app(first_start=False)
    app.db.add_song(sample_song)
    async with app.run_test(size=(80, 24)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        app.screen.query_one(TabbedContent).active = "albums"
        await pilot.pause(0.5)
        assert len(app.screen.query("AlbumsWidget")) == 1


async def test_moving_through_the_albums_with_the_keyboard_scrolls_at_once(make_real_app, sample_song, monkeypatch):
    # each key held down restarted a smooth scroll that the screen could not draw fast enough: the view trailed the
    # focused album and went on moving half a second after the key was let go
    app = make_real_app(first_start=False)
    for i in range(40):  # 8 rows of 5
        app.db.add_song(dataclasses.replace(sample_song, title=f"Song {i}", album=f"Album {i:02}", filepath=f"/{i}.mp3"))
    async with app.run_test(size=(80, 24)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        app.screen.query_one(TabbedContent).active = "albums"
        await pilot.pause(0.5)
        page = app.screen.query_one("AlbumsPage")
        app.screen.query_one("AlbumsGrid").focus()
        await pilot.pause()
        animated = []
        animate = page.animate
        def record(attribute, *args, **kwargs):
            animated.append(attribute)
            return animate(attribute, *args, **kwargs)
        monkeypatch.setattr(page, "animate", record)
        for _ in range(7):
            await pilot.press("down")
        await pilot.pause(0.3)
        assert page.scroll_y > 0
        assert "scroll_y" not in animated
        assert page.region.contains_region(app.focused.region)


async def test_a_long_album_name_is_cut_to_one_line_so_the_year_still_shows(make_real_app, sample_song):
    from textual.geometry import Region
    app = make_real_app(first_start=False)
    app.db.add_song(dataclasses.replace(sample_song, album="Metal Gear Rising: Revengeance Original Soundtrack", year=2013))
    async with app.run_test(size=(80, 24)) as pilot:
        await wait_for_screen(app, pilot, MainScreen)
        app.screen.query_one(TabbedContent).active = "albums"
        await pilot.pause(0.5)
        widget = app.screen.query_one("AlbumsWidget")
        lines = [strip.text.rstrip() for strip in widget.render_lines(Region(0, 0, widget.size.width, widget.size.height))]
        assert lines[1].startswith("Metal Gear") and lines[1].endswith("…")
        assert lines[3] == "2013"
