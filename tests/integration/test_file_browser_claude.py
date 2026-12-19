from pathlib import Path

import pytest
from textual.app import App
from textual.widgets import ListView, Static

from app.ui.components.file import FileBrowser


class BrowserApp(App):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.selected = []
    def compose(self):
        yield FileBrowser(self.path)
    def on_file_browser_selected(self, event: FileBrowser.Selected):
        self.selected.append(Path(event.path))


@pytest.mark.parametrize("index, expected", [
    (0, ""),          # ".." picks the folder being viewed, not "<folder>/<parent name>"
    (1, "Albums"),    # a subfolder picks that subfolder
    (2, ""),          # a file picks the folder being viewed
])
async def test_select_folder_picks_highlighted_folder_or_current(tmp_path, index, expected):
    (tmp_path / "Albums").mkdir()
    (tmp_path / "a.mp3").write_bytes(b"")
    app = BrowserApp(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        app.query_one(ListView).index = index
        await pilot.pause()
        want = tmp_path / expected if expected else tmp_path
        assert str(app.query_one("#selected-file-display", Static).content) == want.name
        await pilot.click("#select-button")
        await pilot.pause()
        assert app.selected == [want]
