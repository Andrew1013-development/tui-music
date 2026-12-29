from textual import on
from textual.app import ComposeResult
from textual.containers import Vertical, HorizontalGroup
from textual.validation import Integer
from textual.widgets import Input, Label, Select, Switch

class PlaybackOptions(Vertical):
    """Startup and playback choices, shared by Settings and first setup. Each change is saved to app.cf at once."""
    def compose(self) -> ComposeResult:
        cf = self.app.cf
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(cf.remember, animate=False, id="remember")
            yield Label("Remember playback state from previous session")
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(cf.resume, animate=False, id="resume")
            yield Label("Automatically resume from previous session")
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Shuffle algorithm")
            yield Select([("Balanced", 0), ("True Random", 1), ("Never repeat", 2)], value=cf.shuffle_algorithm, id="shuffle_algorithm")
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Volume increments")
            yield Input(
                str(cf.volume_interval),
                placeholder="Volume step in %...",
                type="integer",
                validators=Integer(minimum=1, maximum=50, failure_description="Must be an integer between 1 - 50 percent"),
                valid_empty=False,
                id="volume_interval"
            )
        with HorizontalGroup(classes="settings-inline"):
            yield Label("Playback increments")
            yield Input(
                str(cf.playback_interval),
                placeholder="Playback step in seconds...",
                type="integer",
                validators=Integer(minimum=1, maximum=60, failure_description="Must be an integer between 1 - 60 seconds"),
                valid_empty=False,
                id="playback_interval"
            )
    @on(Switch.Changed, "#remember")
    def _remember(self, event: Switch.Changed) -> None:
        self.app.cf.remember = event.value
    @on(Switch.Changed, "#resume")
    def _resume(self, event: Switch.Changed) -> None:
        self.app.cf.resume = event.value
    @on(Select.Changed, "#shuffle_algorithm")
    def _shuffle_algorithm(self, event: Select.Changed) -> None:
        self.app.cf.shuffle_algorithm = event.value
    @on(Input.Changed, "#volume_interval, #playback_interval")
    def _step(self, event: Input.Changed) -> None:
        # saved on every keystroke, as before the extraction
        try:
            step = int(event.value)
        except ValueError: # empty, or a sign with no digits yet
            return
        if event.input.id == "volume_interval":
            self.app.cf.volume_interval = step
        else:
            self.app.cf.playback_interval = step

class OnlineOptions(Vertical):
    """The online services that have a setting, shared by Settings and first setup. Each change is saved to app.cf at once."""
    def compose(self) -> ComposeResult:
        cf = self.app.cf
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(cf.rich_presence, animate=False, id="rich_presence")
            yield Label("Enable Discord Rich Presence")
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(cf.lrc, animate=False, id="lrc")
            yield Label("Download lyrics from LRCLIB")
        with HorizontalGroup(classes="settings-inline"):
            yield Switch(cf.last_fm, animate=False, id="last_fm")
            yield Label("Download artist information from last.fm")
    @on(Switch.Changed, "#rich_presence")
    def _rich_presence(self, event: Switch.Changed) -> None:
        self.app.cf.rich_presence = event.value
        self.app.rp.set_enabled(event.value, self.app.ap.current_time) # shows the current song at once, or clears it
    @on(Switch.Changed, "#lrc")
    def _lrc(self, event: Switch.Changed) -> None:
        self.app.cf.lrc = event.value # applies from the next song played
    @on(Switch.Changed, "#last_fm")
    def _last_fm(self, event: Switch.Changed) -> None:
        self.app.cf.last_fm = event.value
