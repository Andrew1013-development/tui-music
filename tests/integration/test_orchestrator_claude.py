from unittest.mock import MagicMock, AsyncMock, create_autospec

import pytest

from app.core.config import Configuration
from app.core.controller import LibraryController
from app.core.database import Database
from app.core.orchestrator import MessageOrchestrator
from app.ui.first_setup import FirstSetupScreen
from app.core.textual.messages import (
    AppMessage,
    AppStart,
    AppExit,
    AppRestart,
    AppReset,
    DatabaseUpdate,
)


@pytest.fixture
def make_app():
    """Factory for a fake Textual App good enough to drive
    MessageOrchestrator.orchestrate() without a real Textual runtime.

    app.cf / app.db are create_autospec(..., spec_set=True) fakes built
    from the *real* Configuration/Database classes (Phases 2 & 3). This
    is a deliberate choice over a bare MagicMock() or Mock(spec=...):
      - spec_set=True rejects reads AND writes of attributes that don't
        exist on the real class (a bare MagicMock would silently accept
        a typo'd attribute name).
      - create_autospec additionally binds real method signatures via
        inspect.signature, so calling e.g. db.purge_library() with the
        wrong number of arguments raises TypeError, exactly as it would
        against the real Database. Mock(spec=Database) alone does NOT
        give you this -- it only restricts which attribute *names*
        exist; each accessed attribute is still an unconstrained plain
        Mock once you call it. Verified directly before writing this
        fixture (see conversation history / handoff doc for the
        exploratory session that confirmed this distinction).

    app.get_screen("main").query_one(selector) is wired to a per-selector dict so that,
    e.g., "#songs_view" and "#albums_grid" resolve to distinguishable
    mock widgets -- a bare MagicMock() would return the same shared
    child mock for every selector, making it impossible to assert that
    only the intended widget was touched.

    app.action_quit is an AsyncMock since orchestrate() awaits it.

    app.pop_screen / app.push_screen append to app.call_order so tests
    can assert call *order*, not just that both were called.
    """
    def _make(first_start: bool = False):
        app = MagicMock(name="app")

        app.cf = create_autospec(Configuration, instance=True, spec_set=True)
        app.cf.first_start = first_start

        app.db = create_autospec(Database, instance=True, spec_set=True)
        app.library = create_autospec(LibraryController, instance=True, spec_set=True)

        app.action_quit = AsyncMock(name="action_quit")

        widgets = {}
        def query_one(selector, *args, **kwargs):
            widgets.setdefault(selector, MagicMock(name=f"widget[{selector}]"))
            return widgets[selector]
        main_screen = MagicMock(name="screen[main]")
        main_screen.query_one.side_effect = query_one
        app.get_screen.side_effect = lambda name: {"main": main_screen}[name]
        app.widgets = widgets  # test-only convenience handle, not part of the real App API

        call_order = []
        app.pop_screen.side_effect = lambda *a, **k: call_order.append("pop_screen")
        app.push_screen.side_effect = lambda screen, *a, **k: call_order.append(("push_screen", screen))
        app.call_order = call_order  # test-only convenience handle

        return app
    return _make


@pytest.fixture
def orchestrator(make_app):
    """Most tests don't care about first_start; give them a ready
    (app, orchestrator) pair with the default (first_start=False)."""
    app = make_app()
    return app, MessageOrchestrator(app)


class TestDatabaseUpdateDispatch:
    async def test_songs_target_refreshes_only_songs_view(self, orchestrator):
        app, mo = orchestrator
        await mo.orchestrate(DatabaseUpdate("songs"))

        assert list(app.widgets.keys()) == ["#songs_view"]
        assert app.db.get_all_songs.called
        assert not app.db.get_all_albums.called
        assert not app.db.get_all_playlists.called
    async def test_albums_target_refreshes_only_albums_grid(self, orchestrator):
        app, mo = orchestrator
        await mo.orchestrate(DatabaseUpdate("albums"))

        assert list(app.widgets.keys()) == ["#albums_grid"]
        assert app.db.get_all_albums.called
        assert not app.db.get_all_songs.called
        assert not app.db.get_all_playlists.called
    async def test_playlists_target_refreshes_the_sidebar_and_the_open_playlist(self, orchestrator):
        app, mo = orchestrator
        app.get_screen("main").query_one("#playlists_details").playlist.id = 3
        app.widgets["#playlists_details"].reset_mock()
        await mo.orchestrate(DatabaseUpdate("playlists"))

        assert list(app.widgets.keys()) == ["#playlists_details", "#playlists_sidebar"]
        assert app.db.get_all_playlists.called
        app.db.get_playlist.assert_called_once_with(3)
        app.widgets["#playlists_details"].update_playlist.assert_called_once_with(app.db.get_playlist.return_value)
        assert not app.db.get_all_songs.called
        assert not app.db.get_all_albums.called
    async def test_playlists_target_leaves_details_alone_when_none_is_open(self, orchestrator):
        app, mo = orchestrator
        app.get_screen("main").query_one("#playlists_details").playlist = None
        await mo.orchestrate(DatabaseUpdate("playlists"))

        assert not app.db.get_playlist.called
        assert not app.widgets["#playlists_details"].update_playlist.called
    async def test_nothing_refreshes_before_main_screen_mounts(self, orchestrator):
        # first setup imports before MainScreen exists; it reads the library when it mounts
        app, mo = orchestrator
        app.get_screen("main").is_mounted = False
        await mo.orchestrate(DatabaseUpdate("all"))

        assert app.widgets == {}
        assert not app.db.get_all_songs.called
    async def test_all_target_refreshes_every_widget(self, orchestrator):
        app, mo = orchestrator
        await mo.orchestrate(DatabaseUpdate("all"))

        assert set(app.widgets.keys()) == {"#songs_view", "#albums_grid", "#playlists_sidebar"}
        assert app.db.get_all_songs.called
        assert app.db.get_all_albums.called
        assert app.db.get_all_playlists.called
    async def test_song_id_updates_each_song_table_without_a_rebuild(self, orchestrator):
        app, mo = orchestrator
        tables = [MagicMock(), MagicMock()]
        app.get_screen("main").query.return_value = tables
        await mo.orchestrate(DatabaseUpdate("songs", song_id=7))

        app.db.get_song.assert_called_once_with(7)
        for table in tables:
            table.update_song.assert_called_once_with(app.db.get_song.return_value)
        assert not app.db.get_all_songs.called
        assert app.widgets == {}
    async def test_a_song_removed_before_its_update_arrives_leaves_the_tables_alone(self, orchestrator):
        # a play is counted, then an Update in another thread removes the song before the main thread reads it back
        app, mo = orchestrator
        tables = [MagicMock(), MagicMock()]
        app.get_screen("main").query.return_value = tables
        app.db.get_song.return_value = None
        await mo.orchestrate(DatabaseUpdate("songs", song_id=7))
        for table in tables:
            assert not table.update_song.called  # the removal's own refresh drops the row
    async def test_unrecognized_target_is_a_silent_no_op(self, orchestrator):
        # The match statement in orchestrate() has no `case _:`. Confirmed
        # by running it: an unknown target neither touches any widget nor
        # raises -- documented here as the real, verified behavior rather
        # than assumed from reading the source.
        app, mo = orchestrator
        await mo.orchestrate(DatabaseUpdate("not_a_real_target"))

        assert app.query_one.called is False
        assert app.widgets == {}


class TestAppStartDispatch:
    @pytest.fixture(autouse=True)
    def no_setup_audio(self, monkeypatch):  # AppStart builds a FirstSetupScreen, which opens setup audio
        monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    async def test_first_start_true_pushes_first_setup_screen(self, make_app):
        app = make_app(first_start=True)
        mo = MessageOrchestrator(app)

        await mo.orchestrate(AppStart())

        assert app.call_order[0] == "pop_screen"
        (_, screen), = app.call_order[1:]
        assert isinstance(screen, FirstSetupScreen)  # a fresh instance, so finishing setup can remove it
    async def test_first_start_false_pushes_main_screen(self, make_app):
        app = make_app(first_start=False)
        mo = MessageOrchestrator(app)

        await mo.orchestrate(AppStart())

        assert app.call_order == ["pop_screen", ("push_screen", "main")]
    async def test_pop_screen_always_happens_exactly_once(self, make_app):
        app = make_app(first_start=True)
        mo = MessageOrchestrator(app)

        await mo.orchestrate(AppStart())

        assert app.pop_screen.call_count == 1
        assert app.push_screen.call_count == 1


class TestAppExitDispatch:
    async def test_exit_is_called(self, orchestrator):
        app, mo = orchestrator
        await mo.orchestrate(AppExit())
        assert app.exit.call_count == 1
    async def test_the_session_is_saved_before_exit(self, orchestrator):
        app, mo = orchestrator
        main = app.get_screen("main")
        main.is_mounted = True
        order = []
        main.save_session.side_effect = lambda: order.append("save_session")
        app.exit.side_effect = lambda *a, **k: order.append("exit")
        await mo.orchestrate(AppExit())
        assert order == ["save_session", "exit"]
    async def test_quitting_first_setup_saves_no_session(self, orchestrator):
        app, mo = orchestrator
        main = app.get_screen("main")
        main.is_mounted = False  # MainScreen was never shown
        await mo.orchestrate(AppExit())
        assert not main.save_session.called
        assert app.exit.call_count == 1


class TestAppRestartDispatch:
    async def test_switches_to_main_screen_without_quitting(self, make_app):
        # Finishing setup opens the app; it used to quit instead.
        app = make_app(first_start=True)
        mo = MessageOrchestrator(app)

        await mo.orchestrate(AppRestart())

        app.switch_screen.assert_called_once_with("main")
        assert app.action_quit.await_count == 0
    async def test_first_start_true_flips_to_false(self, make_app):
        app = make_app(first_start=True)
        mo = MessageOrchestrator(app)

        await mo.orchestrate(AppRestart())

        assert app.cf.first_start is False
    async def test_first_start_already_false_stays_false(self, make_app):
        app = make_app(first_start=False)
        mo = MessageOrchestrator(app)

        await mo.orchestrate(AppRestart())

        assert app.cf.first_start is False


class TestAppResetDispatch:
    @pytest.fixture(autouse=True)
    def no_real_screens(self, monkeypatch):  # AppReset builds a FirstSetupScreen (setup audio) and a MainScreen (needs a running app)
        monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
        monkeypatch.setattr("app.ui.main.MainScreen", MagicMock(name="MainScreen"))
    @pytest.fixture
    def reset_app(self, orchestrator):
        app, mo = orchestrator
        app.cf.theme, app.cf.rich_presence = "textual-dark", False  # what reset_config leaves
        order = []
        app.get_screen("main").tracker.stop.side_effect = lambda: order.append("stop counting")
        app.ap.stop.side_effect = lambda: order.append("stop playback")
        app.library.reset.side_effect = lambda: order.append("reset")
        app.switch_screen.side_effect = lambda screen: order.append(("switch_screen", screen))
        app.uninstall_screen.side_effect = lambda name: order.append(("uninstall_screen", name))
        app.install_screen.side_effect = lambda screen, name: order.append(("install_screen", screen, name))
        return app, mo, order
    async def test_reset_goes_through_the_controller(self, reset_app):
        app, mo, _ = reset_app
        await mo.orchestrate(AppReset())
        app.library.reset.assert_called_once_with()
    async def test_reset_stops_playback_resets_then_opens_a_fresh_wizard(self, reset_app):
        app, mo, order = reset_app
        await mo.orchestrate(AppReset())

        assert order[:3] == ["stop counting", "stop playback", "reset"]  # song ids restart after the purge
        (_, wizard), uninstall, (_, main, name) = order[3:]
        assert isinstance(wizard, FirstSetupScreen)  # a fresh one, so finishing removes it (M2)
        assert uninstall == ("uninstall_screen", "main")  # off the stack now, so the switch removes the old MainScreen
        assert name == "main" and main is not app.get_screen("main")  # setup finishes into a new one
        assert app.theme == "textual-dark"  # the reset theme shows at once
        app.rp.stop.assert_called_once_with()  # Discord forgets the purged song
        app.rp.set_enabled.assert_called_once_with(False)  # and follows the reset setting
        assert app.action_quit.await_count == 0  # Reset used to close the app
        assert app.exit.called is False


class TestMessageDispatchIsolation:
    """Cheap regression insurance: orchestrate()'s branches are separate
    `if isinstance(...)` checks, not elif/match, so nothing stops a
    future message type from accidentally tripping an unrelated branch.
    These pin down that today, each message only triggers its own
    handler."""
    async def test_app_exit_touches_nothing_else(self, orchestrator):
        app, mo = orchestrator
        await mo.orchestrate(AppExit())

        assert app.pop_screen.called is False
        assert app.push_screen.called is False
        assert app.query_one.called is False
        assert app.action_quit.await_count == 0
        assert app.exit.called is True
    async def test_database_update_touches_nothing_else(self, orchestrator):
        app, mo = orchestrator
        await mo.orchestrate(DatabaseUpdate("songs"))

        assert app.pop_screen.called is False
        assert app.push_screen.called is False
        assert app.exit.called is False
        assert app.action_quit.await_count == 0
    async def test_app_start_touches_nothing_else(self, make_app):
        app = make_app(first_start=False)
        mo = MessageOrchestrator(app)
        await mo.orchestrate(AppStart())

        assert app.query_one.called is False
        assert app.exit.called is False
        assert app.action_quit.await_count == 0


class TestMessageStrings:
    """Small companion checks for app/core/textual/messages.py. Folded
    into this file rather than a separate tests/unit/test_messages.py:
    the only behavior worth locking down is __str__, and it exists
    specifically to feed orchestrate()'s `logger.info(f"received
    message of type {message}")` line, so it's tightly coupled to this
    module rather than being a standalone unit of pure logic."""
    def test_simple_message_str_is_class_name(self):
        assert str(AppStart()) == "AppStart"
        assert str(AppExit()) == "AppExit"
        assert str(AppRestart()) == "AppRestart"
        assert str(AppReset()) == "AppReset"
    def test_database_update_str_includes_target(self):
        assert str(DatabaseUpdate("songs")) == "database update to songs"
    def test_database_update_stores_target(self):
        msg = DatabaseUpdate("albums")
        assert msg.target == "albums"
    def test_all_messages_are_app_messages(self):
        for cls in (AppStart, AppExit, AppRestart, AppReset):
            assert isinstance(cls(), AppMessage)
        assert isinstance(DatabaseUpdate("all"), AppMessage)
