import sqlite3
import threading
from pathlib import Path
from unittest.mock import ANY, MagicMock, call, create_autospec

from textual.app import App
from textual.widgets import Button, Input, RadioButton, RadioSet, Static, Switch
from textual.widgets._footer import FooterKey

from app.core.audio import AudioPlayback
from app.core.config import Configuration
from app.core.controller import LibraryController
from app.core.online.presence import RichPresence
from app.ui.first_setup import TIP_DELAY, FirstSetupScreen, Page, SpinnerWithText, StatsCard, TipCard

STYLES = Path(__file__).parents[2] / "app" / "ui" / "styles"


class SetupApp(App):
    CSS_PATH = [
        str(STYLES / "pages/welcome.tcss"), str(STYLES / "components/file.tcss"),
        str(STYLES / "components/theme.tcss"), str(STYLES / "components/options.tcss"),
    ]

    def __init__(self, cf, db):
        super().__init__()
        self.cf = cf
        self.db = db
        self.library = LibraryController(self) # real writes; the refreshes it posts go unhandled, as before MainScreen exists
        self.ap = create_autospec(AudioPlayback, instance=True, spec_set=True) # the app's player, idle during setup
        self.rp = create_autospec(RichPresence, instance=True, spec_set=True) # never the real Discord connection
    def on_mount(self):
        self.push_screen(FirstSetupScreen())


async def click(pilot, selector):
    await pilot.click(selector)
    await pilot.pause(0.3)  # Button ignores clicks during its 0.2 s "-active" effect

async def settle(app, pilot):
    await app.workers.wait_for_complete()
    await pilot.pause()

async def to_scanning(pilot, screen):
    await to_page(pilot, screen, "library-scanning")

async def to_page(pilot, screen, page_id):
    for _ in range(screen.PAGE_IDS.index(page_id)):
        await click(pilot, "#next_button")
    assert screen.PAGE_IDS[screen.cur_page] == page_id

def text(screen, selector):
    return str(screen.query_one(selector).content)

def music_folder(path, *names):
    path.mkdir(parents=True, exist_ok=True)
    for name in names:
        (path / name).write_bytes(b"")
    return path

async def test_nav_buttons_block_incomplete_pages(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)  # no audio device in tests
    music_folder(tmp_path, "a.mp3")  # an empty folder lets you skip the import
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
        await settle(app, pilot)
        assert nxt.disabled  # no import yet

        await click(pilot, "#start-scan")
        await settle(app, pilot)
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


async def test_typed_path_is_saved_on_enter_and_counted_on_the_scanning_page(tmp_path, real_cf, db, monkeypatch):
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
        await pilot.pause()
        assert not nxt.disabled
        assert real_cf.library_path == str(other)

        for _ in range(3):
            await click(pilot, "#next_button")
        await settle(app, pilot)
        assert text(screen, "#file-counter") == "0 / 2 files"  # counted the typed folder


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

        await settle(app, pilot)  # Start scanning waits for the count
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
    music_folder(tmp_path, "a.mp3")
    real_cf.library_path = str(tmp_path)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        page = screen.query_one("LibraryScanningPage")
        start = screen.query_one("#start-scan", Button)
        assert page._total_files == 0  # set before the count arrives, so an early import cannot crash
        assert start.disabled
        for _ in range(5):
            await click(pilot, "#next_button")
        await settle(app, pilot)
        assert not start.disabled  # the count arrived
        page.importing = True  # as start_scan sets it while the worker runs
        screen.refresh_nav()
        assert screen.query_one("#prev_button", Button).disabled
        assert screen.query_one("#next_button", Button).disabled


async def test_scan_waits_until_the_page_is_shown(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    calls = []
    monkeypatch.setattr(db, "scan_library", lambda path: calls.append(path) or 1)
    real_cf.library_path = str(tmp_path)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        await settle(app, pilot)
        assert calls == []  # nothing walks the default folder while the user reads page 1

        await to_scanning(pilot, app.screen)
        await settle(app, pilot)
        assert calls == [str(tmp_path)]


async def test_count_for_latest_path_wins(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    first, second = music_folder(tmp_path / "A"), music_folder(tmp_path / "B")
    release = threading.Event()
    def scan(path):
        if path == str(first):
            release.wait(5)  # the old folder's walk is slow and finishes last
            return 5
        return 2
    monkeypatch.setattr(db, "scan_library", scan)
    real_cf.library_path = str(first)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        for _ in range(3):
            await click(pilot, "#prev_button")
        path_input = screen.query_one("#library-path", Input)
        path_input.value = str(second)
        path_input.focus()
        await pilot.press("enter")
        for _ in range(3):
            await click(pilot, "#next_button")
        for _ in range(20):
            if text(screen, "#file-counter") == "0 / 2 files":
                break
            await pilot.pause(0.05)

        release.set()
        await settle(app, pilot)
        assert text(screen, "#file-counter") == "0 / 2 files"
        assert screen.query_one("LibraryScanningPage")._total_files == 2


async def test_import_error_is_shown_and_controls_come_back(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(music_folder(tmp_path / "lib", "a.mp3"))
    app = SetupApp(real_cf, db)
    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(app.library, "import_library", locked)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)
        await click(pilot, "#start-scan")
        await settle(app, pilot)

        assert app.is_running
        assert "Import failed: database is locked" in text(screen, "#title")
        assert screen.query_one("LibraryScanningPage").importing is False
        assert not screen.query_one("#start-scan", Button).disabled  # try again
        assert not screen.query_one("#prev_button", Button).disabled  # or pick another folder
        assert screen.query_one("#next_button", Button).disabled
        assert screen.query_one(SpinnerWithText)._timer is None


async def test_empty_folder_lets_you_continue_without_importing(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(music_folder(tmp_path / "empty", "cover.jpg", "track.m4a"))
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)

        assert screen.query_one("#start-scan", Button).disabled
        assert "No music found" in text(screen, "#title")
        assert ".mp3, .flac, .aac and .wav" in text(screen, "#title")
        assert not screen.query_one("#next_button", Button).disabled

        await click(pilot, "#next_button")
        assert screen.PAGE_IDS[screen.cur_page] == "setup-finished"
        assert "Your library is empty. Import music later from Settings." in text(screen, "#finish-note")


async def test_stats_card_shows_counts_after_import(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(music_folder(tmp_path / "lib", "a.mp3", "b.mp3"))
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)
        assert not screen.query_one(StatsCard).display  # nothing to show before the import
        await click(pilot, "#start-scan")
        await settle(app, pilot)

        songs, albums, artists = db.count_library()
        assert songs == 2
        assert screen.query_one(StatsCard).display
        card = [str(s.content) for s in screen.query_one(StatsCard).query(Static)]
        assert card == ["Songs: 2", f"Albums: {albums}", f"Artists: {artists}"]
        assert text(screen, "#title") == "Imported 2 new songs."
        await click(pilot, "#next_button")
        assert text(screen, "#finish-note") == ""


async def test_unicode_and_long_paths_import(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(music_folder(tmp_path / "Música" / "日本語", "x" * 196 + ".wav"))
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)
        await click(pilot, "#start-scan")
        await settle(app, pilot)

        assert db.library_count == 1
        assert text(screen, "#title") == "Imported 1 new song."


async def test_spinner_timer_runs_only_while_busy(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(music_folder(tmp_path / "lib", "a.mp3"))
    release = threading.Event()
    real_scan = db.scan_library
    def slow_scan(path):
        release.wait(5)
        return real_scan(path)
    monkeypatch.setattr(db, "scan_library", slow_scan)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        spinner = screen.query_one(SpinnerWithText)
        assert spinner._timer is None
        await to_scanning(pilot, screen)
        assert spinner._timer is not None  # moving while it counts

        release.set()
        await settle(app, pilot)
        assert spinner._timer is None  # idle, waiting for Start scanning
        await click(pilot, "#start-scan")
        await settle(app, pilot)
        assert spinner._timer is None  # import finished


def seed_library(db, folder):
    db.import_library(str(folder))  # what an earlier setup or a Settings import left behind


async def test_existing_library_offers_keep_or_replace(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    seed_library(db, music_folder(tmp_path / "old", "a.wav"))
    real_cf.library_path = str(music_folder(tmp_path / "new", "b.wav"))
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)

        assert "already has 1 song" in text(screen, "#existing-note")
        assert screen.query_one("#existing-library", RadioSet).display is True
        assert screen.query_one("#keep-library", RadioButton).value is True
        assert screen.query_one("#replace-library", RadioButton).value is False


async def test_replace_leaves_only_the_new_folder(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    seed_library(db, music_folder(tmp_path / "A", "a1.wav"))
    real_cf.library_path = str(music_folder(tmp_path / "B", "b1.wav", "b2.wav"))
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)
        await click(pilot, "#replace-library")
        await click(pilot, "#start-scan")
        await settle(app, pilot)

        assert sorted(Path(s.filepath).name for s in db.get_all_songs()) == ["b1.wav", "b2.wav"]
        assert text(screen, "#title") == "Imported 2 new songs."


async def test_keep_adds_only_new_files(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    folder = music_folder(tmp_path / "lib", "a.wav")
    seed_library(db, folder)
    music_folder(folder, "b.wav")
    real_cf.library_path = str(folder)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)
        await click(pilot, "#start-scan")  # Keep is selected
        await settle(app, pilot)

        assert sorted(Path(s.filepath).name for s in db.get_all_songs()) == ["a.wav", "b.wav"]
        assert text(screen, "#title") == "Imported 1 new song."


async def test_empty_library_hides_the_choice(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(music_folder(tmp_path / "lib", "a.wav"))
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)

        assert screen.query_one("#existing-library", RadioSet).display is False
        assert screen.query_one("#existing-note", Static).display is False


async def test_choice_is_locked_while_importing(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    seed_library(db, music_folder(tmp_path / "A", "a1.wav"))
    real_cf.library_path = str(music_folder(tmp_path / "B", "b1.wav"))
    app = SetupApp(real_cf, db)
    release = threading.Event()
    real_import = app.library.import_library
    def slow_import(*args, **kwargs):
        release.wait(5)
        return real_import(*args, **kwargs)
    monkeypatch.setattr(app.library, "import_library", slow_import)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)
        await click(pilot, "#start-scan")
        assert screen.query_one("#existing-library", RadioSet).disabled is True

        release.set()
        await settle(app, pilot)
        assert screen.query_one("#existing-library", RadioSet).disabled is False


async def test_empty_folder_after_an_import_says_the_library_keeps_its_songs(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    full, empty = music_folder(tmp_path / "full", "a.wav", "b.wav"), music_folder(tmp_path / "empty")
    real_cf.library_path = str(full)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)
        await click(pilot, "#start-scan")
        await settle(app, pilot)

        for _ in range(3):
            await click(pilot, "#prev_button")
        path_input = screen.query_one("#library-path", Input)
        path_input.value = str(empty)
        path_input.focus()
        await pilot.press("enter")
        for _ in range(3):
            await click(pilot, "#next_button")
        await settle(app, pilot)

        assert "No music found" in text(screen, "#title")
        assert "Your library keeps its 2 songs." in text(screen, "#title")
        assert db.library_count == 2


async def test_playback_choices_are_saved(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(tmp_path)
    real_cf.resume = True
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_page(pilot, screen, "playback-settings")
        assert screen.query_one("#playback-settings").query_one("PlaybackOptions")  # the same controls as Settings

        await click(pilot, "#resume")
        assert real_cf.resume is False
        assert Configuration(real_cf.config_path).resume is False  # saved to config.toml


async def test_online_switches_start_off_and_save(tmp_path, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    (tmp_path / "fresh").mkdir()
    cf = Configuration(str(tmp_path / "fresh" / "config.toml"))  # a fresh install's defaults
    cf.library_path = str(tmp_path)
    app = SetupApp(cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await to_page(pilot, screen, "online")
        page = screen.query_one("#online")
        assert page.query_one("OnlineOptions")
        assert [page.query_one(f"#{name}", Switch).value for name in ("rich_presence", "lrc")] == [False] * 2
        assert not page.query("#last_fm")  # no last.fm feature yet
        assert not any("album art" in str(s.content) for s in page.query(Static))  # no such feature

        await pilot.press("slash")  # open the tip now: appearing later, it narrows the page and can move a switch mid-click
        await click(pilot, "#lrc")
        assert cf.lrc is True
        assert Configuration(cf.config_path).lrc is True
        await click(pilot, "#rich_presence")
        await click(pilot, "#rich_presence")
        assert app.rp.set_enabled.call_args_list == [call(True, ANY), call(False, ANY)]  # Discord follows the switch at once
        assert cf.rich_presence is False


def tip_shown(screen) -> bool:
    return screen.query_one(f"#{screen.PAGE_IDS[screen.cur_page]}", Page).query_one(TipCard).display


async def test_escape_hides_the_tip(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(tmp_path)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        await pilot.press("slash")
        assert tip_shown(screen)
        await pilot.press("escape")
        assert not tip_shown(screen)
        await pilot.pause(TIP_DELAY + 0.3)
        assert not tip_shown(screen)  # the delayed first display does not bring it back


async def test_slash_toggles_the_tip_from_the_next_button(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(tmp_path)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        nxt = screen.query_one("#next_button", Button)
        nxt.focus()
        await pilot.pause()
        shown = []
        for _ in range(3):
            await pilot.press("slash")
            shown.append(tip_shown(screen))
        assert shown == [True, False, True]  # it comes back after being hidden
        await pilot.press("escape")
        assert not tip_shown(screen)
        assert app.focused is nxt
        assert ("/", "Show/hide tip") in [(key.key_display, key.description) for key in screen.query(FooterKey)]


D5_TIPS = [
    "Press [yellow]/[/yellow] to show or hide these tips, and [yellow]m[/yellow] to mute the music.",
    "The theme changes straight away. You can change it later in [yellow]Settings[/yellow].",
    "Pick the folder that holds your music. Subfolders are included. TUIMusic reads [yellow].mp3, .flac, .aac and .wav[/yellow] files and never changes them.",
    "These are only defaults. You can change every one later in [yellow]Settings[/yellow].",
    "Each service stays off until you turn it on, and needs an Internet connection.",
    "Importing reads the tags of each file. Your files are not moved or changed.",
    "Press [yellow]ctrl+p[/yellow] to open the command palette.",
]


async def test_tips_have_no_placeholder_text(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(tmp_path)
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(160, 50)) as pilot:
        screen = app.screen
        tips = [screen.query_one(f"#{page_id}", Page).text_tip for page_id in screen.PAGE_IDS]
        assert not [tip for tip in tips if any(word in tip.lower() for word in ("aircraft", "weapon", "wingmen"))]
        assert tips == D5_TIPS  # the copy the owner approved (plan D5), in page order


async def tab_until_focused(app, pilot, selector):
    target = app.screen.query_one(selector)
    for _ in range(40):
        if app.focused is target:
            return target
        await pilot.press("tab")
    raise AssertionError(f"Tab never reached {selector}")

def on_screen(app, widget):
    """The screen shows where this widget's content starts (an input's text, a switch), so it can be seen and used."""
    try:
        found, _ = app.screen.get_widget_at(*widget.content_region.offset)
    except Exception:
        return False
    return found is widget or widget in found.ancestors_with_self

async def comes_on_screen(app, pilot, widget, timeout=2.0):
    """Focus scrolls the widget into view after a later layout, so wait for it."""
    for _ in range(int(timeout / 0.05)):
        if on_screen(app, widget):
            return True
        await pilot.pause(0.05)
    return on_screen(app, widget)


async def test_every_control_can_be_reached_at_80x24(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    seed_library(db, music_folder(tmp_path / "old", "a.wav"))  # shows the Keep/Replace choice too
    real_cf.library_path = str(music_folder(tmp_path / "new", "b.wav"))
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(80, 24)) as pilot:
        screen = app.screen
        for _ in range(3):
            await click(pilot, "#next_button")
        assert screen.PAGE_IDS[screen.cur_page] == "playback-settings"
        assert not any(w.has_class("page-body") for w in screen.focus_chain)  # scrolling adds no tab stop
        for selector in ("#remember", "#shuffle_algorithm", "#volume_interval", "#playback_interval"):
            widget = await tab_until_focused(app, pilot, selector)
            assert await comes_on_screen(app, pilot, widget), selector

        await tab_until_focused(app, pilot, "#next_button")
        for _ in range(2):
            await pilot.press("enter")
            await pilot.pause(0.3)
        assert screen.PAGE_IDS[screen.cur_page] == "library-scanning"
        await settle(app, pilot)
        for selector in ("#existing-library", "#start-scan"):
            widget = await tab_until_focused(app, pilot, selector)
            assert await comes_on_screen(app, pilot, widget), selector


async def test_start_scanning_is_in_view_at_80x24_without_scrolling(tmp_path, real_cf, db, monkeypatch):
    monkeypatch.setattr("app.ui.first_setup.SetupAudioPlayback", MagicMock)
    real_cf.library_path = str(music_folder(tmp_path / "lib", "a.wav"))
    app = SetupApp(real_cf, db)
    async with app.run_test(size=(80, 24)) as pilot:
        screen = app.screen
        await to_scanning(pilot, screen)
        await settle(app, pilot)
        await pilot.pause(1.6)  # the tip opens after 1.5 s and narrows the page
        start = screen.query_one("#start-scan", Button)
        assert not start.disabled
        assert on_screen(app, start)  # a mouse user sees the page's action
        await click(pilot, "#start-scan")
        await settle(app, pilot)
        assert text(screen, "#title") == "Imported 1 new song."
