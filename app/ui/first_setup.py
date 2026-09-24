from pathlib import Path

from textual import on
from textual.app import ComposeResult, RenderResult
from textual.screen import Screen
from textual.containers import Horizontal, Vertical, Grid
from textual.widget import Widget
from textual.widgets import ContentSwitcher, Static, Button, Footer, Label, ProgressBar, Input, DirectoryTree
from textual.binding import Binding
from textual.timer import Timer
from textual.reactive import reactive

from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from ..core.audio import SetupAudioPlayback
from ..core.textual.messages import AppRestart
from ..core.textual.validators import PathValidator

from .components.file import FileBrowser

TIP_DELAY = 1.5

class StatsCard(Vertical):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.border_title = "Scanning stats"
    def compose(self) -> ComposeResult:
        yield Static("Songs: ?")
        yield Static("Albums: ?")
        yield Static("Artists: ?")

class TipCard(Vertical):
    BINDINGS = [
        Binding("escape", "dismiss")
    ]

    tip_text: str

    def __init__(self, tip_text: str, display: bool, **kwargs):
        super().__init__(**kwargs)
        self.tip_text = tip_text
        self.display = display
    def compose(self) -> ComposeResult:
        yield Static(self.tip_text)
    def action_dismiss(self):
        self.display = False

class SpinnerWithText(Widget):
    _spinner: Spinner
    _timer: Timer

    text: reactive[str] = reactive("")

    def __init__(self, spinner_name: str = "dots", **kwargs):
        super().__init__(**kwargs)
        self._spinner = Spinner(spinner_name)
    def on_mount(self):
        self._timer = self.set_interval(1 / 60, self.refresh)
    def on_unmount(self):
        self._timer.stop()
    def render(self) -> RenderResult:
        grid = Table.grid(padding=(0,1))
        grid.add_column(width=1, no_wrap=True)
        grid.add_column(no_wrap=True)
        grid.add_row(self._spinner, Text(self.text))
        return grid

class Page(Vertical):
    can_focus = True

    BINDINGS = [
        Binding("slash", "toggle_tip", "Toggle tip visibility", key_display="?"),
    ]

    _tip_displayed: bool = False
    _tip_timer: Timer | None = None
    def __init__(self, text_tip: str, display_tip: bool, **kwargs):
        super().__init__(**kwargs)
        self.text_tip = text_tip
        self._tip_displayed = display_tip
    def compose(self) -> ComposeResult:
        with Vertical():
            yield from self.compose_content()
        yield TipCard(self.text_tip, self._tip_displayed)
    def compose_content(self) -> ComposeResult:
        yield from ()
    def on_show(self) -> None:
        if not self._tip_displayed:
            self._tip_timer = self.set_timer(TIP_DELAY, self._display_tip)
    def on_hide(self) -> None:
        if self._tip_timer is not None:
            self._tip_timer.stop()
            self._tip_timer = None
    def action_toggle_tip(self):
        if self._tip_displayed:
            self._hide_tip()
        else:
            self._display_tip()
    def _display_tip(self):
        self.query_one(Vertical).add_class("tip-border")
        self.query_one(TipCard).display = True
        self._tip_displayed = True
        self._tip_timer = None
    def _hide_tip(self):
        self.query_one(Vertical).remove_class("tip-border")
        self.query_one(TipCard).display = False
        self._tip_displayed = False

class FirstSetupScreen(Screen):
    PAGE_IDS = [
        "first-start", "appearance", "library-selection", "playback-settings",
        "online", "library-scanning", "setup-finished"
    ]
    BINDINGS = [
        Binding("left", "retreat_page", "Previous page"),
        Binding("right", "advance_page", "Next page"),
        Binding("m", "mute_bgm", "Mute BGM"),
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
                text_tip="You can select an aircraft for your mission from the list. Check performance parameters and available loadouts, and choose the [yellow]aircraft best suited for the mission ahead.[/yellow]",
                display_tip=False,
                id="first-start",
            )
            yield AppearancePage(
                text_tip="Each aircraft accumulates dirt every time it sorties. Dirt can be removed with [yellow]Clean Aircraft[/yellow].",
                display_tip=False,
                id="appearance",
            )
            yield LibrarySelectionPage(
                text_tip="Select special weaponry from the list to mount on your aircraft. Check performance parameters and ordnance capacity, and choose the [yellow]weapon system best suited for the mission ahead[/yellow].",
                display_tip=False,
                id="library-selection",
            )
            yield PlaybackSettingsPage(
                text_tip="You can load up to [yellow]two types of special weaponry[/yellow] and switch between them during the mission. When loading two types of special weaponry, the payload capacity for each is reduced.",
                display_tip=False,
                id="playback-settings"
            )
            yield OnlinePage(
                text_tip="You can freely select the aircraft for the wingmen who will fly with you on a sortie.",
                display_tip=False,
                id="online"
            )
            yield LibraryScanningPage(
                text_tip="Select aircraft for your wingmen.\nSpecial weaponry is fixed for each aircraft.",
                display_tip=False,
                id="library-scanning"
            )
            yield SetupFinishedPage(
                text_tip="You can mount parts that boost aircraft and weaponry performance. Upgrade parts only affect the [yellow]player's aircraft.[/yellow]",
                display_tip=False,
                id="setup-finished"
            )
        yield Footer()
    def _update(self) -> None:
        self.query_one("#page-switcher", ContentSwitcher).current = self.PAGE_IDS[self.cur_page]
        self.query_one("#setup-progress", Static).content = f"Setup - {self.cur_page + 1} of {len(self.PAGE_IDS)}"
    def on_mount(self):
        self._sap.start_bgm()
        self._update()
    def on_unmount(self):
        self._sap.teardown()
    def action_advance_page(self) -> None:
        self.cur_page += 1
        self.refresh_bindings()
        self._update()
    def action_retreat_page(self) -> None:
        self.cur_page -= 1
        self.refresh_bindings()
        self._update()
    def action_mute_bgm(self):
        self._sap._set_bgm_volume(0.0)
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        cur_page_id = self.PAGE_IDS[self.cur_page]
        match action:
            case "retreat_page":
                if cur_page_id == "library-selection":
                    lib_page = self.query_one(LibrarySelectionPage)
                    return (
                        self.cur_page > 0
                        and lib_page.is_complete
                        and not lib_page.query_one(FileBrowser).display
                    )
                if cur_page_id == "library-scanning":
                    return self.cur_page > 0 and self.query_one(LibraryScanningPage).is_complete
                return self.cur_page > 0
            case "advance_page":
                if cur_page_id == "library-selection":
                    lib_page = self.query_one(LibrarySelectionPage)
                    return (
                        self.cur_page < len(self.PAGE_IDS) - 1
                        and lib_page.is_complete
                        and not lib_page.query_one(FileBrowser).display
                    )
                if cur_page_id == "library-scanning":
                    return self.cur_page < len(self.PAGE_IDS) - 1 and self.query_one(LibraryScanningPage).is_complete
                return self.cur_page < len(self.PAGE_IDS) - 1
        return True

class FirstStartPage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Welcome to TUIMusic!")
        yield Static("A music player for the terminal.")

class AppearancePage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Appearance")
        yield Static("Choose your preferred color scheme")
        yield Static("Choose a theme of your liking")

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
        self.screen.refresh_bindings()
    def _hide_file_browser(self) -> None:
        self.query_one(FileBrowser).display = False
        self.query_one("#browse-button").display = True
        self.query_one("#library-path").display = True
    @on(Button.Pressed, "#browse-button")
    def show_file_browser(self) -> None:
        self.query_one("#browse-button").display = False
        self.query_one("#library-path").display = False
        self.query_one(FileBrowser).display = True
        self.screen.refresh_bindings()
    @on(FileBrowser.Dismissed)
    def hide_file_browser(self) -> None:
        self._hide_file_browser()
        self.screen.refresh_bindings()
    @on(FileBrowser.Selected)
    def close_file_browser(self, event: FileBrowser.Selected):
        self.query_one("#library-path", Input).value = str(event.path)
        self.app.cf.library_path = str(event.path)
        self.screen.query_one(LibraryScanningPage).path_changed = True
        self._hide_file_browser()
        self.is_complete = True
        self.screen.refresh_bindings()
    @on(Input.Submitted)
    def check_path(self, event: Input.Submitted) -> None:
        self.is_complete = event.validation_result.is_valid
        self.screen.refresh_bindings()

class PlaybackSettingsPage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Playback")
        yield Static("Defaults are pre-selected. Most users can just press Next.")

class OnlinePage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Online")
        yield Static("These online integrations add more features to TUIMusic by fetching lyrics, download missing album art and additional information over the Internet to the associated services.")
        yield Static("What online integrations do you want to enable?")
        yield Static("LRCLIB")
        yield Static("Download missing lyrics")
        yield Static("Discord Rich Presence")
        yield Static("Enable status widgets on your Discord profile whenever you listen to music")
        yield Static("last.fm")
        yield Static("Fetches additional artist information")

class LibraryScanningPage(Page):
    _total_files: int
    is_complete: reactive[bool] = reactive(False)
    path_changed: reactive[bool] = reactive(True)

    def compose_content(self) -> ComposeResult:
        yield Static("Scanning your library...", id="title")
        yield SpinnerWithText(id="file-progress")
        yield ProgressBar(total=1)
        yield Static("? / ? files", id="file-counter")
        yield StatsCard()
        yield Button("Start scanning", id="start-scan")
    #def on_show(self) -> None:
    #    self.run_worker(self._refresh_scan())
    @on(Button.Pressed, "#start-scan")
    def start_scan(self) -> None:
        self.query_one("#title", Static).update("Importing your library to TUIMusic...")
        self.query_one("#start-scan", Button).disabled = True
        self.run_worker(self.app.db.import_library(
            self.app.cf.library_path,
            self._update_path,
            self._update_progress,
            self._finish,
        ))
    def watch_path_changed(self, path_changed: bool) -> None:
        if path_changed:
            self.run_worker(self._refresh_scan())
            self.notify("path selection changed")
    async def _refresh_scan(self) -> None:
        self._total_files = await self.app.db.scan_library(self.app.cf.library_path)
        self.notify(f"updated file count is {self._total_files}")
        self.query_one(ProgressBar).update(progress=0, total=self._total_files)
        self.query_one("#file-counter", Static).update(content=f"0 / {self._total_files} files")
        self.query_one("#title", Static).update(content="Scanning complete. Would you like to start importing?")
        self.query_one("#start-scan", Button).disabled = False
        self.path_changed = False
    def _update_path(self, path: str) -> None:
        self.query_one(SpinnerWithText).text = path
    def _update_progress(self, import_cnt: int):
        self.query_one("#file-counter", Static).content = f"{import_cnt} / {self._total_files} files"
        self.query_one(ProgressBar).progress = import_cnt
    def _finish(self, import_cnt: int) -> None:
        self.query_one("#title", Static).update(f"Importing complete.")
        self.is_complete = True
        self.screen.refresh_bindings()

class SetupFinishedPage(Page):
    def compose_content(self) -> ComposeResult:
        yield Static("Setup finished")
        yield Static("TUIMusic is all yours to use!")
        yield Button("Restart to start using TUIMusic", id="restart-button")
    @on(Button.Pressed, "#restart-button")
    def complete_setup(self):
        self.post_message(AppRestart())
