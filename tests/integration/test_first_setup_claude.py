from pathlib import Path
from unittest.mock import MagicMock

from textual.app import App
from textual.widgets import Button, Input

from app.core.controller import LibraryController
from app.ui.first_setup import FirstSetupScreen

STYLES = Path(__file__).parents[2] / "app" / "ui" / "styles"


class SetupApp(App):
    CSS_PATH = [str(STYLES / "pages/welcome.tcss"), str(STYLES / "components/file.tcss"), str(STYLES / "components/theme.tcss")]

    def __init__(self, cf, db):
        super().__init__()
        self.cf = cf
        self.db = db
        self.library = LibraryController(self) # real writes; the refreshes it posts go unhandled, as before MainScreen exists
    def on_mount(self):
        self.push_screen(FirstSetupScreen())


async def click(pilot, selector):
    await pilot.click(selector)
    await pilot.pause(0.3)  # Button ignores clicks during its 0.2 s "-active" effect

async def test_nav_buttons_block_incomplete_pages(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)  # no audio device in tests
    real_cf.library_path = str(tmp_path)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        prev, nxt = screen.query_one("#prev_button", Button), screen.query_one("#next_button", Button)
        assert prev.disabled and not nxt.disabled  # first page

        await click(pilot, "#next_button")
        await click(pilot, "#next_button")
        assert screen.PAGE_IDS[screen.cur_page] == "library-selection"
        assert not nxt.disabled  # existing folder

        path_input = screen.query_one("#library-path", Input)
        path_input.value = str(tmp_path / "missing")
        path_input.focus()
        await pilot.press("enter")
        assert nxt.disabled and prev.disabled  # invalid path blocks both ways
        await click(pilot, "#next_button")
        assert screen.PAGE_IDS[screen.cur_page] == "library-selection"

        path_input.value = str(tmp_path)
        await pilot.press("enter")
        assert not nxt.disabled

        for _ in range(3):
            await click(pilot, "#next_button")
        assert screen.PAGE_IDS[screen.cur_page] == "library-scanning"
        assert nxt.disabled  # no import yet

        await click(pilot, "#start-scan")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert not nxt.disabled
        await click(pilot, "#next_button")
        assert screen.PAGE_IDS[screen.cur_page] == "setup-finished"
        assert nxt.disabled and not prev.disabled  # last page


async def test_missing_library_folder_does_not_crash(tmp_path, real_cf, db, monkeypatch):
    # Default ~/Music may not exist on a fresh install; the hidden FileBrowser used to raise FileNotFoundError.
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(tmp_path / "Music")
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await click(pilot, "#next_button")
        await click(pilot, "#next_button")
        assert screen.PAGE_IDS[screen.cur_page] == "library-selection"
        assert screen.query_one("#next_button", Button).disabled

        await click(pilot, "#browse-button")
        assert "Folder not found." in [str(l.content) for l in screen.query("#file-display Label")]
        await pilot.press("down", "down", "up")  # the message row is disabled, so highlighting skips it


async def test_typed_path_is_saved_on_enter_and_rescanned(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    other = tmp_path / "Other"
    other.mkdir()
    (other / "a.mp3").write_bytes(b"")
    (other / "b.flac").write_bytes(b"")
    real_cf.library_path = str(tmp_path)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        nxt = screen.query_one("#next_button", Button)
        await click(pilot, "#next_button")
        await click(pilot, "#next_button")

        path_input = screen.query_one("#library-path", Input)
        path_input.value = str(other)
        await pilot.pause()
        assert nxt.disabled  # edited but not submitted
        assert real_cf.library_path == str(tmp_path)

        path_input.focus()
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert not nxt.disabled
        assert real_cf.library_path == str(other)
        assert str(screen.query_one("#file-counter").content) == "0 / 2 files"  # rescanned the typed folder


async def test_going_back_and_reimporting_replaces_the_library(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    first, second = tmp_path / "A", tmp_path / "B"
    for folder, names in ((first, ["a1.mp3", "a2.mp3"]), (second, ["b1.mp3"])):
        folder.mkdir()
        for name in names:
            (folder / name).write_bytes(b"")
    real_cf.library_path = str(first)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        prev, nxt = screen.query_one("#prev_button", Button), screen.query_one("#next_button", Button)
        start = screen.query_one("#start-scan", Button)
        for _ in range(5):
            await click(pilot, "#next_button")
        assert screen.PAGE_IDS[screen.cur_page] == "library-scanning"
        assert not prev.disabled  # going back is allowed before an import

        await click(pilot, "#start-scan")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert db.library_count == 2

        for _ in range(3):
            await click(pilot, "#prev_button")
        assert screen.PAGE_IDS[screen.cur_page] == "library-selection"
        path_input = screen.query_one("#library-path", Input)
        path_input.value = str(second)
        path_input.focus()
        await pilot.press("enter")
        for _ in range(3):
            await click(pilot, "#next_button")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert nxt.disabled  # the new folder is not imported yet
        assert not start.disabled  # count is ready
        assert str(screen.query_one("#file-counter").content) == "0 / 1 files"

        await click(pilot, "#start-scan")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert [Path(s.filepath).name for s in db.get_all_songs()] == ["b1.mp3"]  # folder A is gone
        assert not nxt.disabled


async def test_back_is_blocked_while_importing_and_start_waits_for_the_count(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(tmp_path)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        page = screen.query_one("LibraryScanningPage")
        start = screen.query_one("#start-scan", Button)
        assert page._total_files == 0  # set before the count arrives, so an early import cannot crash
        for _ in range(5):
            await click(pilot, "#next_button")
        page.importing = True  # as start_scan sets it while the worker runs
        screen.refresh_nav()
        assert screen.query_one("#prev_button", Button).disabled
        assert screen.query_one("#next_button", Button).disabled
        assert not start.disabled  # the count arrived during the walk to this page
