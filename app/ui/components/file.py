import logging
import os
from pathlib import Path
from collections.abc import Iterable
from textual import on
from platform import system

from textual.app import ComposeResult
from textual.binding import Binding
from textual.message import Message
from textual.containers import Vertical, HorizontalGroup
from textual.widgets import ListItem, ListView, Static, Label, Button, Select
from textual.widgets.option_list import Option

logger = logging.getLogger(__name__)

class FileItem(ListItem):
    _path: Path
    _is_dir: bool
    _is_parent: bool

    ICON_FOLDER = "📁"
    ICON_FILE = "📄"
    @property
    def path(self):
        return self._path
    @property
    def is_dir(self):
        return self._is_dir
    def __init__(self, path: Path, is_parent: bool = False):
        super().__init__()
        self._path = path
        self._is_dir = path.is_dir()
        self._is_parent = is_parent
    def compose(self) -> ComposeResult:
        icon = self.ICON_FOLDER if self._path.is_dir() else self.ICON_FILE
        name = ".." if self._is_parent else str(self._path.name)
        yield Label(f"{icon} {name}")

class FileView(ListView):
    pass

class FileBrowser(Vertical):
    class Dismissed(Message):
        pass
    class Selected(Message):
        path: Path

        def __init__(self, path: Path):
            super().__init__()
            self.path = path

    # widget definitions / attributes
    BINDINGS = [
        Binding("backspace", "parent_dir"),
        Binding("escape", "dismiss"),
        Binding("left", "advance_drive"),
        Binding("right", "retreat_drive"),
    ]

    # class attributes
    path: Path
    drives: list[str]
    drive_idx: int = 0 # fallback when no drive matches, e.g. a UNC path

    def __init__(
            self, 
            path: str | Path,
            display: bool = True,
            **kwargs
        ):
        super().__init__(**kwargs)
        if isinstance(path, Path):
            self.path = path
        else:
            self.path = Path(path).resolve()
        self.drives = os.listdrives() if hasattr(os, "listdrives") else ["/"] # listdrives: Windows-only, 3.12+
        for idx, drv in enumerate(self.drives):
            if Path(drv).drive == self.path.drive:
                self.drive_idx = idx
                break
        self.display = display
    def compose(self) -> ComposeResult:
        with HorizontalGroup(id="path-bar"):
            yield Select(
                [(drv, idx) for (idx, drv) in enumerate(self.drives)], 
                id="drive-select",
                value=self.drive_idx,
                allow_blank=False,
            )
            yield Static(id="path-display")
        yield FileView(id="file-display")
        with HorizontalGroup():
            yield Label("Folder: ")
            yield Static(id="selected-file-display")
        with HorizontalGroup():
            yield Button("Select folder", id="select-button")
            yield Button("Cancel", id="cancel-button")
    def on_mount(self) -> None:
        self.refresh_bindings()
        self._refresh()
    def on_show(self):
        self.query_one(ListView).focus()
    def _target(self) -> Path:
        """The folder "Select folder" picks: the highlighted subfolder, else the folder being viewed."""
        item = self.query_one(ListView).highlighted_child
        if isinstance(item, FileItem) and item.is_dir and not item._is_parent:
            return item.path
        return self.path
    @on(ListView.Highlighted)
    def _update_file_display(self):
        target = self._target()
        self.query_one("#selected-file-display", Static).update(content=target.name or str(target)) # drive roots have no name
    @on(ListView.Selected)
    def _navigate_to_selected(self, event: ListView.Selected):
        if event.item.is_dir:
            self.path = event.item.path
            self._refresh()
    @on(Select.Changed, "#drive-select")
    def _navigate_to_drive_root(self, event: Select.Changed):
        next_drive = Path(self.drives[event.value])
        if next_drive.drive != self.path.drive: # discriminate between initial folder and drive selection
            self.path = next_drive
        self._refresh()
    # actions
    def action_parent_dir(self):
        self.path = self.path.parent
        self._refresh()
    def action_advance_drive(self):
        pass
    def action_retreat_drive(self):
        pass
    # dynamic bindings
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        match action:
            case "advance_drive": # Windows-exclusive feature
                return system() == "Windows"
            case "retreat_drive": # Windows-exclusive feature
                return system() == "Windows"
            case _:
                return True
    @on(Button.Pressed, "#cancel-button")
    def action_dismiss(self):
        self.display = False
        self.post_message(self.Dismissed())
    @on(Button.Pressed, "#select-button")
    def action_select(self):
        self.post_message(self.Selected(self._target()))
    def _refresh(self):
        entries = []
        
        file_display = self.query_one("#file-display", ListView)
        path_display = self.query_one("#path-display", Static)
        file_display.clear()

        if self.path.parent != self.path:
            entries.append(FileItem(self.path.parent, is_parent=True))
        try:
            paths = sorted(
                self.path.iterdir(),
                key=lambda p: (not p.is_dir(), p.name.lower())
            )
            entries.extend([FileItem(Path(f).resolve()) for f in paths])
        except PermissionError:
            entries.append(ListItem(Label("Permission denied."), disabled=True))
        except FileNotFoundError: # e.g. the default ~/Music on a fresh install; ".." still leads out. disabled: no .path to highlight
            entries.append(ListItem(Label("Folder not found."), disabled=True))
        file_display.extend(entries)
        path_display.update(content=str(self.path))
