import importlib
import logging
import shutil
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.core.config import Configuration
from app.core.textual.messages import AppRestart, DatabaseUpdate
from app.ui.first_setup import FirstSetupScreen
from app.ui.main import MainScreen

REPO = Path(__file__).parents[2]


@pytest.fixture
def make_real_app(tmp_path, monkeypatch):
    """The real TUIMusic, run in tmp_path: it opens database.db, schema.sql, config.toml and tuimusic.log in the cwd."""
    shutil.copy(REPO / "schema.sql", tmp_path)
    monkeypatch.chdir(tmp_path)
    root_handlers = logging.root.handlers[:]
    main = importlib.import_module("main")  # its basicConfig(force=True) swaps the root handlers
    monkeypatch.setattr(main, "AudioPlayback", MagicMock)  # no audio device
    monkeypatch.setattr(main, "RichPresence", MagicMock)   # never touch Discord
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    def _make(first_start: bool):
        Configuration("config.toml").first_start = first_start
        return main.TUIMusic()
    yield _make
    for h in logging.root.handlers:
        h.close()
    logging.root.handlers[:] = root_handlers


async def wait_for_screen(app, pilot, screen_class):
    for _ in range(60):  # the loading screen hands off after 2.5 s
        if isinstance(app.screen, screen_class):
            await pilot.pause()  # the screen is active before its widgets are composed
            return
        await pilot.pause(0.1)
    raise AssertionError(f"never reached {screen_class.__name__}, stuck on {type(app.screen).__name__}")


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
