from textual.app import ComposeResult
from textual.widgets import Static, DirectoryTree

class FoldersPage(Static):
    def compose(self) -> ComposeResult:
        yield DirectoryTree(self.app.cf.library_path)