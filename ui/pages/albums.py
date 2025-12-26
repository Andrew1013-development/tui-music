from textual.app import ComposeResult
from textual.containers import Grid
from textual.widgets import Placeholder

class AlbumsPage(Grid):
    def compose(self) -> ComposeResult:
        yield Placeholder()
        yield Placeholder()
        yield Placeholder()
        yield Placeholder()
        yield Placeholder()
        yield Placeholder()