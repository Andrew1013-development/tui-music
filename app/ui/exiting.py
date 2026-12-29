from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import LoadingIndicator, Static

from app.core.textual.messages import AppExit

class ExitingScreen(Screen):
    def compose(self) -> ComposeResult:
        yield Static("Shutting down...")
        yield LoadingIndicator()
    def on_mount(self):
        # config.toml and the database are written as they change, so there is nothing to wait for.
        # Exit after one paint rather than at once: this screen is seen, and a message posted just
        # before quitting gets a frame to bubble up to the app first, instead of racing AppExit.
        self.call_after_refresh(self.post_message, AppExit())
