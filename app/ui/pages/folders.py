from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Static, DirectoryTree

from pathlib import Path
from datetime import datetime
from typing import Iterable

class FoldersTree(DirectoryTree):
    def __init__(self, path):
        super().__init__(path)
    def filter_paths(self, paths: Iterable[Path]) -> Iterable[Path]:
        return [path for path in paths if path.suffix in ("", ".mp3", ".flac")]

class FoldersPage(Horizontal):
    BINDINGS = [
        Binding("escape", "return", "Return to tree")
    ]

    def compose(self) -> ComposeResult:
        yield FoldersTree(self.app.cf.library_path)
        yield FileDetails()
    def on_directory_tree_file_selected(self, event: DirectoryTree.FileSelected):
        if not event.path.is_file(): # a missing library root is reported as a selected "file"
            return
        self.add_class("details")
        self.query_one(FileDetails).populate(event.path)
    def action_return(self):
        self.remove_class("details")

class FileDetails(VerticalScroll):
    def compose(self) -> ComposeResult:
        # general information
        yield Static(id="filename")
        yield Static(id="filesize")
        yield Static(id="filetype")
        # audio information
        yield Static(id="format")
        yield Static(id="channels")
        yield Static(id="bitrate")
        yield Static(id="sample_rate")
        yield Static(id="encoder")
        # file information
        yield Static(id="date_modified")
        yield Static(id="date_created")
        yield Static(id="date_added")
        yield Static(id="filepath")
    def populate(self, filepath: Path):
        self.query_one("#filename", Static).content = filepath.name
        self.query_one("#filesize", Static).content = f"File size: "
        self.query_one("#filetype", Static).content = f"File type: "
        self.query_one("#format", Static).content = f"Format: "
        self.query_one("#channels", Static).content = f"Channels: "
        self.query_one("#bitrate", Static).content = f"Bitrate: "
        self.query_one("#sample_rate", Static).content = f"Sample rate: "
        self.query_one("#encoder", Static).content = f"Encoder: "
        self.query_one("#date_modified", Static).content = f"Date modified: {datetime.fromtimestamp(filepath.stat().st_mtime).strftime("%d/%m/%Y %I:%M %p")}"
        # shortcut: Linux has no st_birthtime, st_ctime there is last metadata change; use statx when Python exposes it
        self.query_one("#date_created", Static).content = f"Date created: {datetime.fromtimestamp(getattr(filepath.stat(), "st_birthtime", filepath.stat().st_ctime)).strftime("%d/%m/%Y %I:%M %p")}"
        self.query_one("#date_added", Static).content = f"Date added: "
        self.query_one("#filepath", Static).content = f"File path: "