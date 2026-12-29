from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import LoadingIndicator, Static

from ..core.textual.messages import AppStart

class LoadingScreen(Screen):
    def compose(self) -> ComposeResult:
        yield Static("Starting up...")
        yield LoadingIndicator()
    def on_mount(self):
        # TUIMusic.__init__ has already opened the database and config, so hand off at once.
        # Posted from here, AppStart's pop_screen() runs only once this screen is on the stack.
        self.post_message(AppStart())
