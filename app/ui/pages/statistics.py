from platform import platform, python_version_tuple

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static

from app.core.helpers import format_time_full, folder_size, format_storage_size

class StatisticsPage(VerticalScroll):
    def compose(self) -> ComposeResult:
        yield Static("Lifetime")
        yield Static(id="listen_time")
        yield Static(id="plays")
        yield Static(id="completions")
        yield Static("Library")
        yield Static(id="library_count")
        yield Static(id="library_duration")
        yield Static(id="library_size")
        yield Static("System")
        yield Static(id="python_info")
        yield Static(id="os_info")
    def on_mount(self):
        self.show_counts()
        # walks the whole library folder, so only once
        self.query_one("#library_size", Static).content = f"Storage usage: {format_storage_size(folder_size(self.app.cf.library_path))}"
        self.query_one("#python_info", Static).content = f"Python runtime: Python {".".join(python_version_tuple())}"
        self.query_one("#os_info", Static).content = f"OS: {platform()}"
    def on_show(self):
        self.show_counts() # listening and plays grow while music plays, so read them each time the tab opens
    def show_counts(self):
        self.query_one("#listen_time", Static).content = f"Listening time: {format_time_full(self.app.db.listened)}"
        self.query_one("#plays", Static).content = f"Total plays: {self.app.db.plays} plays"
        self.query_one("#completions", Static).content = f"Total completions: {self.app.db.completions} completions"
        self.query_one("#library_count", Static).content = f"Library size: {self.app.db.library_count} songs"
        self.query_one("#library_duration", Static).content = f"Library runtime: {format_time_full(self.app.db.library_duration)}"
