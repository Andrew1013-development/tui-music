from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static

#from core.models import Genre

class GenresPage(VerticalScroll):
    def compose(self) -> ComposeResult:
        yield Static("genre page placeholder")