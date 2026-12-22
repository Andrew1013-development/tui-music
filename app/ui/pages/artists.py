from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.events import Key
from textual.widget import Widget
from textual.widgets import Static, Label

from app.core.models import Artist
from app.core.helpers import hash_string_to_color

class ArtistsPage(VerticalScroll):
    def compose(self) -> ComposeResult:
        yield Static("artist page placeholder")