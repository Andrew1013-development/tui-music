import logging
import sqlite3
from time import monotonic

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, TabbedContent, TabPane, Static, Footer, Log

from app.ui.pages.songs import SongsPage, SongsView, LyricsView, PlaybackInfo
from app.ui.pages.albums import AlbumsPage
from app.ui.pages.artists import ArtistsPage
from app.ui.pages.playlists import PlaylistsPage
from app.ui.pages.folders import FoldersPage
from app.ui.pages.settings import SettingsPage
from app.ui.pages.about import AboutPage
from app.ui.pages.statistics import StatisticsPage
from app.ui.modals import QuitModal
from app.core.tracker import Completed, Listened, PlayCounted, PlayTracker

logger = logging.getLogger(__name__)

UPDATE_INTERVAL = 1 / 60
TRACK_INTERVAL = 1 / 4

class MainScreen(Screen):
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
    ]
    def __init__(self):
        super().__init__()
        self.app.ap.set_volume(self.app.cf.volume)
        self.tracker = PlayTracker()
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True, time_format="%H:%M:%S")
        with TabbedContent(initial="songs"):
            with TabPane("Songs", id="songs"):
                yield SongsPage()
            with TabPane("Albums", id="albums"):
                yield AlbumsPage()
            with TabPane("Artists", id="artists"):
                yield ArtistsPage()
            with TabPane("Genres", id="genres", disabled=True):
                yield Static("genres page placeholder")
            with TabPane("Playlists", id="playlists"):
                yield PlaylistsPage()
            with TabPane("Folders", id="folders"):
                yield FoldersPage()
            with TabPane("Settings", id="settings"):
                yield SettingsPage()
            with TabPane("About", id="about"):
                yield AboutPage()
            with TabPane("Statistics",id="statistics"):
                yield StatisticsPage()
            with TabPane("Logs", id="logs", disabled=True):
                yield Log()
        yield PlaybackInfo()
        yield Footer()
    def on_mount(self):
        self.ui_timer = self.set_interval(UPDATE_INTERVAL, self.update_ui, pause=True)
        self.set_interval(TRACK_INTERVAL, self.track_playback) # ui_timer pauses during seeks, so it can't drive this
        self.query_one(PlaybackInfo).update_controls(self.app.cf.volume, self.app.cf.loop, self.app.cf.shuffle)
    # actions -> bind to keypresses
    def action_toggle_play(self):
        if self.app.ap.playing:
            self.app.ap.pause()
            self.app.rp.pause(self.app.ap.current_time)
            self.ui_timer.pause()
        else:
            self.app.ap.resume()
            self.app.rp.resume(self.app.ap.current_time)
            self.ui_timer.resume()
    def action_prev(self):
        table = self.query_one(SongsView)
        table.move_cursor(row=table.cursor_row - 1, animate=False)
        table.action_select_cursor()
    def action_next(self):
        table = self.query_one(SongsView)
        table.move_cursor(row=table.cursor_row + 1, animate=True)
        table.action_select_cursor()
    def action_loop(self):
        self.app.cf.loop = not self.app.cf.loop
        self.app.ap.toggle_loop(self.app.cf.loop)
        self.query_one(PlaybackInfo).update_controls(self.app.cf.volume, self.app.cf.loop, self.app.cf.shuffle)
    def action_shuffle(self):
        self.app.cf.shuffle = not self.app.cf.shuffle
        self.query_one(PlaybackInfo).update_controls(self.app.cf.volume, self.app.cf.loop, self.app.cf.shuffle)
    def action_help(self):
        self.notify("Help menu will be implemented soon", title="Help")
    def action_vol_up(self):
        self.app.ap.set_volume(min(self.app.cf.volume + self.app.cf.volume_interval, 100))
        self.app.cf.volume = min(self.app.cf.volume + self.app.cf.volume_interval, 100)
        self.query_one(PlaybackInfo).update_controls(self.app.cf.volume, self.app.cf.loop, self.app.cf.shuffle)
    def action_vol_down(self):
        self.app.ap.set_volume(max(self.app.cf.volume - self.app.cf.volume_interval, 0))
        self.app.cf.volume = max(self.app.cf.volume - self.app.cf.volume_interval, 0)
        self.query_one(PlaybackInfo).update_controls(self.app.cf.volume, self.app.cf.loop, self.app.cf.shuffle)
    async def action_quit(self) -> None:
        if self.app.ap.playing:
            self.app.push_screen(QuitModal())
        else:
            self.app.exit()
    def track_playback(self):
        ap = self.app.ap
        # current_time first: it drops to 0 when a song ends, and must not be mistaken for a loop
        for event in self.tracker.tick(position=ap.current_time, playing=ap.playing, active=ap.active, now=monotonic()):
            if isinstance(event, Completed): # Discord's progress bar runs on timestamps, so move it when the pass ends
                if ap.active:
                    self.app.rp.seek(ap.current_time) # looped back to the start
                else:
                    self.app.rp.stop()
            self.count_event(event)
    @work(thread=True) # a library import can hold the database for seconds
    def count_event(self, event: PlayCounted | Completed | Listened):
        try:
            match event:
                case PlayCounted():
                    self.app.library.record_play(event.song_id)
                case Completed():
                    self.app.library.record_completion(event.song_id)
                case Listened():
                    self.app.library.record_listening(event.song_id, event.seconds)
        except (ValueError, sqlite3.Error) as e: # the song was removed while playing, or the database is busy
            logger.warning(f"could not count {event}: {e}")
    def update_ui(self):
        if self.app.ap.playing:
            self.query_one(PlaybackInfo).update_progress(self.app.ap.current_time)
        self.query_one(LyricsView).update_time(self.app.ap.current_time)
