import logging
from functools import partial

from textual import on
from textual.app import ComposeResult, RenderResult
from textual.screen import Screen
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widget import Widget
from textual.widgets import ContentSwitcher, Static, Button, Footer, Label, ProgressBar, Input, RadioButton, RadioSet
from textual.binding import Binding
from textual.timer import Timer
from textual.reactive import reactive
from textual.markup import escape
from textual.worker import Worker, WorkerState

from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from ..core.audio import SetupAudioPlayback
from ..core.textual.messages import AppRestart
from ..core.textual.validators import PathValidator

from .components.file import FileBrowser
from .components.options import OnlineOptions, PlaybackOptions
from .components.theme import ThemePicker

TIP_DELAY = 1.5

logger = logging.getLogger(__name__)

class StatsCard(Vertical):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.border_title = "Scanning stats"
    def compose(self) -> ComposeResult:
        yield Static("Songs: ?", id="stats-songs")
        yield Static("Albums: ?", id="stats-albums")
        yield Static("Artists: ?", id="stats-artists")
    def update_counts(self, songs: int, albums: int, artists: int) -> None:
        self.query_one("#stats-songs", Static).update(f"Songs: {songs}")
        self.query_one("#stats-albums", Static).update(f"Albums: {albums}")
        self.query_one("#stats-artists", Static).update(f"Artists: {artists}")

class TipCard(Vertical):
    """Shown and hidden by its Page; the keys are FirstSetupScreen's, since nothing in here takes focus."""
    tip_text: str

    def __init__(self, tip_text: str, display: bool, **kwargs):
        super().__init__(**kwargs)
        self.tip_text = tip_text
        self.display = display
    def compose(self) -> ComposeResult:
        yield Static(self.tip_text)

class SpinnerWithText(Widget):
    """Spins only between start() and stop(), so an idle page runs no timer."""
    _spinner: Spinner
    _timer: Timer | None = None

    text: reactive[str] = reactive("")

    def __init__(self, spinner_name: str = "dots", **kwargs):
        super().__init__(**kwargs)
        self._spinner = Spinner(spinner_name)
    def start(self) -> None:
        if self._timer is None:
            self._timer = self.set_interval(1 / 60, self.refresh)
    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
    def render(self) -> RenderResult:
        grid = Table.grid(padding=(0,1))
        grid.add_column(width=1, no_wrap=True)
        grid.add_column(no_wrap=True)
        grid.add_row(self._spinner, Text(self.text))
        return grid

class Page(Vertical):
    can_focus = True

    _tip_displayed: bool = False # shown once, or hidden by the user: no more automatic display
    _tip_timer: Timer | None = None
    def __init__(self, text_tip: str, display_tip: bool, **kwargs):
        super().__init__(**kwargs)
        self.text_tip = text_tip
        self._tip_displayed = display_tip
    def compose(self) -> ComposeResult:
        # scrolls when the terminal is too short for the page, e.g. 80x24. Not a tab stop: a focused control scrolls itself into view
        with VerticalScroll(classes="page-body", can_focus=False):
            yield from self.compose_content()
        yield TipCard(self.text_tip, self._tip_displayed)
    def compose_content(self) -> ComposeResult:
        yield from ()
    def on_show(self) -> None:
        if not self._tip_displayed:
            self._tip_timer = self.set_timer(TIP_DELAY, self._display_tip)
    def on_hide(self) -> None:
        self._stop_tip_timer()
    def _stop_tip_timer(self) -> None:
        if self._tip_timer is not None:
            self._tip_timer.stop()
            self._tip_timer = None
    def action_toggle_tip(self):
        if self.query_one(TipCard).display:
            self._hide_tip()
        else:
            self._display_tip()
    def _display_tip(self):
        self._stop_tip_timer()
        self.query_one(".page-body").add_class("tip-border")
        self.query_one(TipCard).display = True
        self._tip_displayed = True
    def _hide_tip(self):
        self._stop_tip_timer() # hidden before its delayed first display: it stays hidden
        self.query_one(".page-body").remove_class("tip-border")
        self.query_one(TipCard).display = False
        self._tip_displayed = True

class FirstSetupScreen(Screen):
    PAGE_IDS = [
        "first-start", "appearance", "library-selection", "playback-settings",
        "online", "library-scanning", "setup-finished"
    ]
    BINDINGS = [
        Binding("m", "mute_bgm", "Mute/unmute BGM"),
        # on the screen, not the page or the tip, so they work wherever focus is (the Previous/Next buttons too)
        Binding("slash", "toggle_tip", "Show/hide tip", key_display="/"),
        Binding("escape", "hide_tip", "Hide tip", show=False),
    ]

    cur_page: int = 0

    def __init__(self):
        super().__init__()
        self._sap = SetupAudioPlayback()
    def compose(self) -> ComposeResult:
        with Horizontal(id="brand-bar"):
            yield Label("TUIMusic", id="brand-badge")
            yield Label("Setup - ? of ?", id="setup-progress")
        with ContentSwitcher(initial=self.PAGE_IDS[0], id="page-switcher"):
            yield FirstStartPage(
                text_tip="Press [yellow]/[/yellow] to show or hide these tips, and [yellow]m[/yellow] to mute the music.",
                display_tip=False,
                id="first-start",
            )
            yield AppearancePage(
                text_tip="The theme changes straight away. You can change it later in [yellow]Settings[/yellow].",
                display_tip=False,
                id="appearance",
            )
            yield LibrarySelectionPage(
                text_tip="Pick the folder that holds your music. Subfolders are included. TUIMusic reads [yellow].mp3, .flac, .aac and .wav[/yellow] files and never changes them.",
                display_tip=False,
                id="library-selection",
            )
            yield PlaybackSettingsPage(
                text_tip="These are only defaults. You can change every one later in [yellow]Settings[/yellow].",
                display_tip=False,
                id="playback-settings"
            )
            yield OnlinePage(
                text_tip="Each service stays off until you turn it on, and needs an Internet connection.",
                display_tip=False,
                id="online"
            )
            yield LibraryScanningPage(
                text_tip="Importing reads the tags of each file. Your files are not moved or changed.",
                display_tip=False,
                id="library-scanning"
            )
            yield SetupFinishedPage(
                text_tip="Press [yellow]ctrl+p[/yellow] to open the command palette.",
                display_tip=False,
                id="setup-finished"
            )
        with Horizontal(id="navigation-bar"):
            yield Button("Previous", id="prev_button")
            yield Button("Next", id="next_button")
        yield Footer()
    def _update(self) -> None:
        self.query_one("#page-switcher", ContentSwitcher).current = self.PAGE_IDS[self.cur_page]
        self.query_one("#setup-progress", Static).content = f"Setup - {self.cur_page + 1} of {len(self.PAGE_IDS)}"
        self.refresh_nav()
    def on_mount(self):
        self._sap.start_bgm()
        self._update()
    def on_unmount(self):
        self._sap.teardown()
    @on(Button.Pressed, "#prev_button")
    def action_prev_page(self) -> None:
        if self.can_leave(forward=False):
            self.cur_page -= 1
            self._sap.sfx_back()
            self._update()
    @on(Button.Pressed, "#next_button")
    def action_next_page(self) -> None:
        if self.can_leave(forward=True):
            self.cur_page += 1
            self._sap.sfx_confirm()
            self._update()
    def action_mute_bgm(self):
        self._sap.toggle_bgm_mute()
    def _page(self) -> Page:
        return self.query_one(f"#{self.PAGE_IDS[self.cur_page]}", Page)
    def action_toggle_tip(self) -> None:
        self._page().action_toggle_tip()
    def action_hide_tip(self) -> None:
        self._page()._hide_tip()
    def can_leave(self, forward: bool) -> bool:
        page_id = self.PAGE_IDS[self.cur_page]
        if page_id == "library-selection":
            lib_page = self.query_one(LibrarySelectionPage)
            if not lib_page.is_complete or lib_page.query_one(FileBrowser).display:
                return False
        if page_id == "library-scanning":
            scan_page = self.query_one(LibraryScanningPage)
            if scan_page.importing or (forward and not scan_page.is_complete): # back is fine until an import starts
                return False
        return self.cur_page < len(self.PAGE_IDS) - 1 if forward else self.cur_page > 0
    def refresh_nav(self) -> None:
        """Pages call this when their completeness changes."""
        self.query_one("#prev_button", Button).disabled = not self.can_leave(forward=False)
        self.query_one("#next_button", Button).disabled = not self.can_leave(forward=True)

class FirstStartPage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Welcome to TUIMusic!")
        yield Static("A music player for the terminal.")

class AppearancePage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Appearance")
        yield Static("Choose your preferred color scheme")
        yield Static("Choose a theme of your liking")
        yield ThemePicker()

class LibrarySelectionPage(Page):
    is_complete: reactive[bool] = reactive(False)

    def compose_content(self) -> ComposeResult:
        yield Static("Music Library")
        yield Static("Where do you store your music?")
        yield Input(
            value=self.app.cf.library_path,
            validators=PathValidator(),
            validate_on=["submitted"],
            id="library-path",
        )
        yield Button("Browse", id="browse-button")
        yield FileBrowser(self.app.cf.library_path, display=False)
    def on_mount(self) -> None:
        input_widget = self.query_one("#library-path", Input)
        result = input_widget.validate(input_widget.value)
        self.is_complete = result is None or result.is_valid
        self.screen.refresh_nav()
    def _hide_file_browser(self) -> None:
        self.query_one(FileBrowser).display = False
        self.query_one("#browse-button").display = True
        self.query_one("#library-path").display = True
    @on(Button.Pressed, "#browse-button")
    def show_file_browser(self) -> None:
        self.query_one("#browse-button").display = False
        self.query_one("#library-path").display = False
        self.query_one(FileBrowser).display = True
        self.screen.refresh_nav()
    @on(FileBrowser.Dismissed)
    def hide_file_browser(self) -> None:
        self._hide_file_browser()
        self.screen.refresh_nav()
    @on(FileBrowser.Selected)
    def close_file_browser(self, event: FileBrowser.Selected):
        self.query_one("#library-path", Input).value = str(event.path)
        self.app.cf.library_path = str(event.path)
        self._hide_file_browser()
        self.is_complete = True
        self.screen.refresh_nav()
    @on(Input.Changed, "#library-path")
    def edit_path(self, event: Input.Changed) -> None:
        # Next stays off while the box differs from the saved path: an edit counts once submitted with Enter
        self.is_complete = event.value == self.app.cf.library_path and PathValidator().validate(event.value).is_valid
        self.screen.refresh_nav()
    @on(Input.Submitted, "#library-path")
    def check_path(self, event: Input.Submitted) -> None:
        if event.validation_result.is_valid and event.value != self.app.cf.library_path:
            self.app.cf.library_path = event.value
        self.is_complete = event.validation_result.is_valid
        self.screen.refresh_nav()

class PlaybackSettingsPage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Playback")
        yield Static("Defaults are pre-selected. Most users can just press Next.")
        yield PlaybackOptions()

class OnlinePage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Online")
        yield Static("These add features to TUIMusic through services on the Internet.")
        yield Static("What online integrations do you want to enable?")
        yield OnlineOptions()

class LibraryScanningPage(Page):
    _total_files: int = 0
    _path: str = ""
    _seen_cnt: int = 0
    _imported: bool = False # this wizard has imported a folder
    _existing_songs: int = 0 # songs in the library when the wizard opened
    _scanned_path: str | None = None # the folder the count on screen is for
    _progress_timer: Timer | None = None
    importing: bool = False
    is_complete: reactive[bool] = reactive(False)

    def compose_content(self) -> ComposeResult:
        yield Static("Scanning your library...", id="title")
        yield SpinnerWithText(id="file-progress")
        yield ProgressBar(total=1)
        yield Static("? / ? files", id="file-counter")
        yield StatsCard()
        yield Static("", id="existing-note")
        with RadioSet(id="existing-library"):
            yield RadioButton("Keep them and add new files", value=True, id="keep-library")
            yield RadioButton("Replace them with this folder", id="replace-library")
        yield Button("Start scanning", id="start-scan", disabled=True) # enabled once the count is in
    def on_mount(self) -> None:
        self._existing_songs = self.app.db.count_library()[0]
        self.query_one(StatsCard).display = False # it has nothing to show before an import, and would push Start scanning off a short screen
        shown = self._existing_songs > 0 # only a library that was there before setup needs the choice
        self.query_one("#existing-note", Static).display = shown
        self.query_one("#existing-library", RadioSet).display = shown
        if shown:
            self.query_one("#existing-note", Static).update(
                f"Your library already has {self._songs(self._existing_songs)}. What should the import do with them?"
            )
    @staticmethod
    def _songs(n: int) -> str:
        return f"{n} song{'' if n == 1 else 's'}"
    def _purge_first(self) -> bool:
        """Replace empties the library first. Without an earlier library, a second import replaces this wizard's first."""
        if self._existing_songs > 0:
            return self.query_one("#replace-library", RadioButton).value
        return self._imported
    def on_show(self) -> None:
        path = self.app.cf.library_path
        if path == self._scanned_path or self.importing:
            return
        self._scanned_path = path
        self.is_complete = False # the new folder must be counted, then imported or found empty, before Next
        self.query_one("#title", Static).update(f"Counting the music in {escape(path)}...")
        self.query_one("#file-counter", Static).update("? / ? files")
        self.query_one("#start-scan", Button).disabled = True
        self.query_one(SpinnerWithText).start()
        self.screen.refresh_nav()
        self.run_worker(partial(self._count, path), thread=True, exclusive=True, group="scan", exit_on_error=False)
    def _count(self, path: str) -> None:
        """Runs on a worker thread, since a big library takes a while to walk."""
        total = self.app.db.scan_library(path)
        self.app.call_from_thread(self._show_count, path, total)
    def _show_count(self, path: str, total: int) -> None:
        if path != self.app.cf.library_path or self.importing: # a newer folder was picked while this one was walked
            return
        self._total_files = total
        self.query_one(SpinnerWithText).stop()
        self.query_one(ProgressBar).update(progress=0, total=total)
        self.query_one("#file-counter", Static).update(f"0 / {total} files")
        if total == 0:
            kept = self.app.db.count_library()[0]
            self.query_one("#title", Static).update(
                f"No music found in {escape(path)}. TUIMusic reads .mp3, .flac, .aac and .wav files."
                + (f" Your library keeps its {self._songs(kept)}." if kept else "")
            )
            self.is_complete = True # setup can finish with an empty library
        else:
            self.query_one("#title", Static).update("Scanning complete. Would you like to start importing?")
            self.query_one("#start-scan", Button).disabled = False
        self.screen.refresh_nav()
    @on(Button.Pressed, "#start-scan")
    def start_scan(self) -> None:
        self.query_one("#title", Static).update("Importing your library to TUIMusic...")
        self.query_one("#start-scan", Button).disabled = True
        self.query_one(SpinnerWithText).start()
        self.query_one("#existing-library", RadioSet).disabled = True
        self.importing = True
        self._seen_cnt = 0
        self.screen.refresh_nav()
        self._progress_timer = self.set_interval(0.1, self._show_progress)
        self.run_worker(
            partial(self._import, self.app.cf.library_path, self._purge_first()),
            thread=True, exclusive=True, group="import", exit_on_error=False,
        )
    def _import(self, path: str, purge: bool) -> None:
        """Runs on a worker thread: the callbacks only store values, and the timer shows them."""
        if purge:
            self.app.library.purge_library()
        import_cnt = self.app.library.import_library(path, self._update_path, self._update_progress)
        self.app.call_from_thread(self._finish, import_cnt)
    @on(Worker.StateChanged)
    def _worker_failed(self, event: Worker.StateChanged) -> None:
        if event.state != WorkerState.ERROR or event.worker.group not in ("scan", "import"):
            return
        error = event.worker.error
        logger.error("setup %s failed", event.worker.group, exc_info=error)
        self.query_one(SpinnerWithText).stop()
        if event.worker.group == "scan":
            self._scanned_path = None # count again when the page is shown again
            self.query_one("#title", Static).update(f"Could not read {escape(self.app.cf.library_path)}: {escape(str(error))}")
        else:
            self._stop_progress()
            self.importing = False
            self.query_one("#existing-library", RadioSet).disabled = False
            self.query_one("#title", Static).update(f"Import failed: {escape(str(error))}")
            self.query_one("#start-scan", Button).disabled = False # try again, or go back and pick another folder
        self.screen.refresh_nav()
    def _update_path(self, path: str) -> None:
        self._path = path
    def _update_progress(self, seen_cnt: int):
        self._seen_cnt = seen_cnt
    def _show_progress(self) -> None:
        self.query_one(SpinnerWithText).text = self._path
        self.query_one("#file-counter", Static).content = f"{self._seen_cnt} / {self._total_files} files"
        self.query_one(ProgressBar).progress = self._seen_cnt
    def _stop_progress(self) -> None:
        if self._progress_timer is not None:
            self._progress_timer.stop()
            self._progress_timer = None
    def _finish(self, import_cnt: int) -> None:
        self.importing = False
        self.query_one("#existing-library", RadioSet).disabled = False
        self._imported = True
        self._stop_progress()
        self._show_progress()
        self.query_one(SpinnerWithText).stop()
        self.query_one(StatsCard).update_counts(*self.app.db.count_library())
        self.query_one(StatsCard).display = True
        self.query_one("#title", Static).update(f"Imported {import_cnt} new song{'' if import_cnt == 1 else 's'}.")
        self.is_complete = True
        self.screen.refresh_nav()

class SetupFinishedPage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Setup finished")
        yield Static("TUIMusic is all yours to use!")
        yield Static("", id="finish-note")
        yield Button("Start using TUIMusic", id="restart-button")
    def on_show(self) -> None:
        empty = self.app.db.count_library()[0] == 0
        self.query_one("#finish-note", Static).update("Your library is empty. Import music later from Settings." if empty else "")
    @on(Button.Pressed, "#restart-button")
    def complete_setup(self):
        self.post_message(AppRestart())
