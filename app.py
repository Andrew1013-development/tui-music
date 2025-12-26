from textual.app import App, SystemCommand, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Header, TabbedContent, TabPane, Static, Footer, Log, ProgressBar

from ui.pages.songs import SongsPage, SongsView, PlaybackInfo
from ui.pages.albums import AlbumsPage
from ui.pages.folders import FoldersPage
from ui.pages.settings import SettingsPage
from ui.pages.about import AboutPage
from ui.modals import QuitModal

from core.database import Database
from core.audio import AudioPlayback
from core.config import Configuration
from core.online.presence import RichPresence
from core.online.lrc import LRCLyrics
from core.misc import suy

UPDATE_INTERVAL = 1 / 60

class TUIMusic(App[None]):
    db: Database
    ap: AudioPlayback
    cf: Configuration
    rp: RichPresence
    ll: LRCLyrics

    TITLE = "TUIMusic"
    SUB_TITLE = suy.get_string()
    CSS_PATH = [
        "./ui/styles/modals/quit_modal.tcss",
        "./ui/styles/modals/properties_modal.tcss",
        "./ui/styles/songs/songs_search.tcss",
        "./ui/styles/songs/songs_view.tcss",
        "./ui/styles/songs/playback_info.tcss",
        "./ui/styles/settings/settings_page.tcss",
    ]
    BINDINGS = [
        # playback controls
        Binding("space", "toggle_play", "Play / Pause", show=False),
        Binding("f1", "prev", "Previous", key_display="F1"),
        Binding("f2", "next", "Next", key_display="F2"),
        Binding("f3", "loop", "Loop", key_display="F3"),
        Binding("f4", "shuffle", "Shuffle", key_display="F4"),
        Binding("-", "vol_down", "Vol-", key_display="-"),
        Binding("=", "vol_up", "Vol+", key_display="+"),
        Binding("h", "help", "Help"),
        Binding("q", "quit", "Quit", show=False),
    ]
    
    def __init__(self):
        super().__init__()
        self.db = Database()
        self.ap = AudioPlayback()
        self.cf = Configuration()
        #self.rp = RichPresence()
        #self.ll = LRCLyrics()
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True, time_format="%H:%M:%S")
        with TabbedContent(initial="songs"):
            with TabPane("Songs", id="songs"):
                yield SongsPage()
            with TabPane("Albums", id="albums"):
                yield AlbumsPage()
            with TabPane("Artists", id="artists"):
                yield Static("artists page placeholder")
            with TabPane("Genres", id="genres"):
                yield Static("genres page placeholder")
            with TabPane("Playlists", id="playlists"):
                yield Static("playlists page placeholder")
            with TabPane("Folders", id="folders"):
                yield FoldersPage()
            with TabPane("Settings", id="settings"):
                yield SettingsPage()
            with TabPane("About", id="about"):
                yield AboutPage()
            with TabPane("Logs", id="logs", disabled=True):
                yield Log()
        yield PlaybackInfo()
        yield Footer()
    def on_mount(self):
        self._ui_timer = self.set_interval(UPDATE_INTERVAL, self.update_ui, pause=True)
        self.query_one(PlaybackInfo).update_controls(self.cf.volume, self.cf.loop, self.cf.shuffle)
    # actions -> bind to keypresses
    def action_toggle_play(self):
        if self.ap.playing:
            self.ap.pause()
            self._ui_timer.pause()
        else:
            self.ap.resume()
            self._ui_timer.resume()
    def action_prev(self):
        table = self.query_one(SongsView)
        table.move_cursor(row=table.cursor_row - 1, animate=False)
        table.action_select_cursor()
    def action_next(self):
        table = self.query_one(SongsView)
        table.move_cursor(row=table.cursor_row + 1, animate=True)
        table.action_select_cursor()
    def action_loop(self):
        self.cf.loop = not self.cf.loop
        self.ap.toggle_loop(self.cf.loop)
        self.query_one(PlaybackInfo).update_controls(self.cf.volume, self.cf.loop, self.cf.shuffle)
    def action_shuffle(self):
        self.cf.shuffle = not self.cf.shuffle
        self.query_one(PlaybackInfo).update_controls(self.cf.volume, self.cf.loop, self.cf.shuffle)
    def action_help(self):
        self.notify("Help menu will be implemented soon", title="Help")
    def action_vol_up(self):
        self.ap.set_volume(min(self.cf.volume + self.cf.volume_interval, 100))
        self.cf.volume = min(self.cf.volume + self.cf.volume_interval, 100)
        self.query_one(PlaybackInfo).update_controls(self.cf.volume, self.cf.loop, self.cf.shuffle)
    def action_vol_down(self):
        self.ap.set_volume(max(self.cf.volume - self.cf.volume_interval, 0))
        self.cf.volume = max(self.cf.volume - self.cf.volume_interval, 0)
        self.query_one(PlaybackInfo).update_controls(self.cf.volume, self.cf.loop, self.cf.shuffle)
    async def action_quit(self) -> None:
        if self.ap.playing:
            self.push_screen(QuitModal())
        else:
            self.exit()
    def update_ui(self):
        if self.ap.playing:
            self.query_one(PlaybackInfo).update_progress(self.ap.current_time)
            pass
            
if __name__ == "__main__":
    app = TUIMusic()
    app.run()