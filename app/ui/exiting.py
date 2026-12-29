from time import sleep

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import LoadingIndicator, Static

from app.core.textual.messages import AppExit

class ExitingScreen(Screen):
    def compose(self) -> ComposeResult:
        yield Static("Shutting down...")
        yield LoadingIndicator()
    def on_mount(self):
        self.run_cleanup_tasks()
    @work(exclusive=True, thread=True)
    def run_cleanup_tasks(self):
        sleep(2.5)
        self.app.call_from_thread(self.post_message, AppExit())