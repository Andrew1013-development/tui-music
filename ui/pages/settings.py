from textual import on
from textual.app import ComposeResult
from textual.containers import VerticalScroll, VerticalGroup, HorizontalGroup
from textual.widgets import Static, Switch, Input, Button, Select, Label
from textual.validation import Integer

class SettingsPage(VerticalScroll):
    def compose(self) -> ComposeResult:
        yield Static("Configuration")
        # startup settings
        yield Static("Startup behaviour")
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(animate=False, id="remember")
            yield Label("Remember playback state from previous session")
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(animate=False, id="resume")
            yield Label("Automatically resume from previous session")
        # library settings
        yield Static("Library", classes="heading-2")
        with VerticalGroup():
            yield Static("Library path (absolute directory)")
            yield Input(id="library_path")
            with HorizontalGroup():
                yield Button("Import", id="import_button")
                yield Button("Update", id="update_button", disabled=True)
                yield Button("Purge", id="purge_button")
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Update library")
            yield Select([("On startup", 0), ("On interval", 1), ("Manual", 2)], id="library_update")
        yield Static("Playback", classes="heading-2")
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Shuffle algorithm")
            yield Select([("Balanced", 0), ("True Random", 1), ("Never repeat", 2)], id="shuffle_algorithm")
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Volume increments")
            yield Input(
                placeholder="Volume step in %...",
                validators=Integer(minimum=1, maximum=50, failure_description="Must be an integer between 1 - 50 percent"),
                id="volume_interval"
            )
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Playback increments")
            yield Input(
                placeholder="Playback step in seconds...",
                validators=Integer(minimum=1, maximum=60, failure_description="Must be an integer between 1 - 60 seconds"),
                id="playback_interval"
            )
        # online settings
        yield Static("Online", classes="heading-2")
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(animate=False, id="rich_presence")
            yield Label("Enable Discord Rich Presence")
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(animate=False, id="lrc")
            yield Label("Download lyrics from LRCLIB")
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(animate=False, id="last_fm")
            yield Label("Download artist information from last.fm")
        yield Static("Debug")
    def on_mount(self):
        self.query_one("#remember", Switch).value = self.app.cf.remember
        self.query_one("#resume", Switch).value = self.app.cf.resume
        self.query_one("#library_path", Input).value = self.app.cf.library_path
        self.query_one("#library_update", Select).value = self.app.cf.library_update
        self.query_one("#shuffle_algorithm", Select).value = self.app.cf.shuffle_algorithm
        self.query_one("#playback_interval", Input).value = str(self.app.cf.playback_interval)
        self.query_one("#volume_interval", Input).value = str(self.app.cf.volume_interval)
        self.query_one("#rich_presence", Switch).value = self.app.cf.rich_presence
        self.query_one("#lrc", Switch).value = self.app.cf.lrc
        self.query_one("#last_fm", Switch).value = self.app.cf.last_fm
    def on_switch_changed(self, event: Switch.Changed):
        match (event.switch.id):
            case "remember":
                self.app.cf.remember = event.value
            case "resume":
                self.app.cf.resume = event.value
            case "rich_presence":
                self.app.cf.rich_presence = event.value
            case "lrc":
                self.app.cf.lrc = event.value
            case "last_fm":
                self.app.cf.last_fm = event.value
    def on_select_changed(self, event: Select.Changed):
        match (event.select.id):
            case "library_update":
                self.app.cf.library_update = event.value
            case "shuffle_algorithm":
                self.app.cf.shuffle_algorithm = event.value
    def on_input_changed(self, event: Input.Submitted):
        match (event.input.id):
            case "volume_interval":
                self.app.cf.volume_interval = event.value
            case "playback_interval":
                self.app.cf.playback_interval = event.value
    @on(Button.Pressed, "#import_button")
    def import_library(self):
        path = self.query_one("#library_path", Input).value
        self.notify(f"Importing library from {path}...", title="Library")
        self.app.cf.library_path = path
        self.app.db.import_library(path)
        self.notify("Importing complete.", title="Library")
    @on(Button.Pressed, "#update_button")
    def refresh_library(self):
        self.notify("Updating library...", title="Library")
        #self.app.db.update_library()
        self.notify("Updating complete.", title="Library")
    @on(Button.Pressed, "#purge_button")
    def purge_library(self):
        self.notify("Purging library...", title="Library")
        self.app.db.purge_library()
        self.notify("Purging complete", title="Library")