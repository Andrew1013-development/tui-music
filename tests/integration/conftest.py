from unittest.mock import create_autospec

import pytest
from textual.app import App, ComposeResult
from textual.screen import Screen
from textual.widget import Widget

from app.core.config import Configuration
from app.core.database import Database
from app.core.audio import AudioPlayback
from app.core.controller import LibraryController
from app.core.online.presence import RichPresence
from app.core.tracker import PlayTracker


_CONFIG_TOML_TEMPLATE = """[startup]
first_start = false
remember = true
resume = true

[library]
path = '{library_path}'
update = 0

[playback]
volume = 100
volume_interval = 5
playback_interval = 10
loop = false
shuffle = false
shuffle_algorithm = 0

[online]
rich_presence = false
lrc = false
last_fm = false

[debug]
logging_level = 20

[build]
version = "v0.0.1"
revision = 10
number = 291
flag = "A"

[appearance]
color_scheme = 0
theme = "textual-dark"
"""


@pytest.fixture
def real_cf(tmp_path):
    """A real Configuration backed by a real temp config.toml (per the
    user's explicit decision for Phase 5: real Configuration over a temp
    file, uniformly, rather than autospec -- SettingsPage alone touches
    a dozen-plus fields, and every other page's config reads/writes get
    natural round-trip behavior for free this way).
    library_path defaults to tmp_path itself (a real, empty directory)
    so StatisticsPage's real folder_size()/os.walk() call has somewhere
    valid to point at without a test needing to set it up separately;
    tests that need specific files on disk can override cf.library_path
    directly, since it's a normal settable property."""
    config_path = tmp_path / "config.toml"
    config_path.write_text(_CONFIG_TOML_TEMPLATE.format(library_path=str(tmp_path)))
    return Configuration(str(config_path))


@pytest.fixture
def fake_db():
    """create_autospec(..., spec_set=True): binds real Database method
    signatures (arity-checks calls) and rejects reads/writes of
    attributes that don't exist on the real class. Same rationale as
    Phase 4's MessageOrchestrator fixtures."""
    return create_autospec(Database, instance=True, spec_set=True)


@pytest.fixture
def fake_library():
    """Pages write through app.library; tests check its calls instead of fake_db writes."""
    return create_autospec(LibraryController, instance=True, spec_set=True)


@pytest.fixture
def fake_ap():
    """AudioPlayback's __init__ opens a real system audio device; never
    instantiate the real class in tests."""
    ap = create_autospec(AudioPlayback, instance=True, spec_set=True)
    ap.current_time = 0.0  # play_song and the seeks hand it to the tracker
    return ap


@pytest.fixture
def fake_rp():
    """RichPresence's __init__ spins a background thread and attempts a
    real Discord IPC connection; never instantiate the real class in
    tests."""
    return create_autospec(RichPresence, instance=True, spec_set=True)


class FakeTimer:
    """Stand-in for the real app's `self.ui_timer` (a textual.timer.Timer
    created via `set_interval` in the real MainScreen.on_mount).
    SongsView/AlbumsDetails/PlaylistsDetails all call
    `self.screen.ui_timer.pause()/.resume()` on row selection and seek
    actions -- this just records call counts instead of actually
    scheduling anything."""
    def __init__(self):
        self.pause_calls = 0
        self.resume_calls = 0
    def pause(self):
        self.pause_calls += 1
    def resume(self):
        self.resume_calls += 1


class HarnessScreen(Screen):
    """Minimal stand-in for the real MainScreen. Provides exactly the
    things SongsView/AlbumsDetails/PlaylistsDetails reach into
    `self.screen` for: a `ui_timer`, a `tracker` and a `PlaybackInfo` sibling widget
    -- without pulling in the entire real MainScreen (every tab, every
    page), which would blur this phase into Phase 6."""
    def __init__(self, *content_widgets: Widget, include_playback_info: bool = True):
        super().__init__()
        self._content_widgets = content_widgets
        self._include_playback_info = include_playback_info
    def compose(self) -> ComposeResult:
        yield from self._content_widgets
        if self._include_playback_info:
            from app.ui.pages.songs import PlaybackInfo
            yield PlaybackInfo()
    def on_mount(self):
        self.ui_timer = FakeTimer()
        self.tracker = PlayTracker()
    def track_playback(self):
        """MainScreen reads the player here and counts what it finds; a harness counts nothing."""
    def settle(self, thaw: bool = True):
        """MainScreen freezes the library out of the garbage collector's walk here; a harness has nothing to freeze."""


class HarnessApp(App):
    """Stand-in for the real TUIMusic App class. Exposes db/cf/ap/rp as
    public attributes the way every page expects via `self.app.*`, and
    uses HarnessScreen as its default screen (matching how the real App
    overrides `get_default_screen()`)."""
    def __init__(self, *content_widgets, db, cf, ap, rp, library, include_playback_info=True):
        super().__init__()
        self.db = db
        self.library = library
        self.cf = cf
        self.ap = ap
        self.rp = rp
        self._content_widgets = content_widgets
        self._include_playback_info = include_playback_info
    def get_default_screen(self) -> Screen:
        return HarnessScreen(*self._content_widgets, include_playback_info=self._include_playback_info)


@pytest.fixture
def make_harness_app(fake_db, real_cf, fake_ap, fake_rp, fake_library):
    """Factory fixture: pass the page widget(s) to mount, get back an
    unstarted HarnessApp wired to the standard fakes (overridable per
    call for tests that need specific db/cf/ap/rp instances). Use as:

        app = make_harness_app(SongsPage())
        async with app.run_test() as pilot:
            ...
    """
    def _make(*content_widgets, db=None, cf=None, ap=None, rp=None, library=None, include_playback_info=True):
        return HarnessApp(
            *content_widgets,
            db=db if db is not None else fake_db,
            cf=cf if cf is not None else real_cf,
            ap=ap if ap is not None else fake_ap,
            rp=rp if rp is not None else fake_rp,
            library=library if library is not None else fake_library,
            include_playback_info=include_playback_info,
        )
    return _make
