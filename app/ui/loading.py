from time import sleep

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import LoadingIndicator, Static

from ..core.textual.messages import AppStart

class LoadingScreen(Screen):
    def compose(self) -> ComposeResult:
        yield Static("Starting up...")
        yield LoadingIndicator()
    def on_mount(self):
        self.run_startup_tasks()
    @work(exclusive=True, thread=True)
    def run_startup_tasks(self):
        sleep(2.5)
        self.post_message(AppStart())
    