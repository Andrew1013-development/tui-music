from textual import on
from textual.app import ComposeResult
from textual.containers import Vertical, HorizontalGroup
from textual.widgets import DataTable, Label, RadioButton, RadioSet, Select

class ThemePicker(Vertical):
    """Color scheme + theme selection with a live preview. Saves to app.cf and applies to app.theme."""
    def _options(self, dark: bool) -> list[tuple[str, str]]:
        return [(name.replace("-", " ").title(), name) for name, t in self.app.available_themes.items() if t.dark == dark]
    def compose(self) -> ComposeResult:
        dark = self.app.cf.color_scheme != 1 # 0 = dark, 1 = light; old configs may hold 2 (custom, dropped)
        options = self._options(dark)
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Color scheme")
            with RadioSet(id="color-scheme"):
                yield RadioButton("Dark mode", value=dark)
                yield RadioButton("Light mode", value=not dark)
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Theme")
            theme = self.app.cf.theme
            yield Select(options, value=theme if theme in dict(options).values() else Select.NULL, id="theme")
        yield DataTable(cursor_type="row")
    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Title", "Artist", "Album")
        table.add_rows([(f"Song {i}", f"Artist {i}", f"Album {i}") for i in range(1, 4)])
    @on(RadioSet.Changed, "#color-scheme")
    def _change_scheme(self, event: RadioSet.Changed) -> None:
        self.app.cf.color_scheme = event.index
        self.query_one("#theme", Select).set_options(self._options(event.index == 0))
    @on(Select.Changed, "#theme")
    def _change_theme(self, event: Select.Changed) -> None:
        if event.value is Select.NULL:
            return
        self.app.theme = event.value # live preview: Textual themes are app-wide
        self.app.cf.theme = event.value
