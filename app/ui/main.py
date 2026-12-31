import logging
import sqlite3
from functools import partial
from time import monotonic

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, TabbedContent, TabPane, Static, Log

from app.ui.pages.songs import SongsPage, SongsView, LyricsView, PlaybackInfo
from app.ui.pages.albums import AlbumsPage, AlbumsGrid
from app.ui.pages.artists import ArtistsPage
from app.ui.pages.playlists import PlaylistsPage
from app.ui.pages.folders import FoldersPage
from app.ui.pages.settings import SettingsPage
from app.ui.pages.about import AboutPage
from app.ui.pages.statistics import StatisticsPage
from app.ui.modals import QuitModal
from app.ui.components.footer import StableFooter
from app.core.helpers import freeze_long_lived
from app.core.models import Song
from app.core.shuffle import Shuffler
from app.core.textual.messages import AppExit
from app.core.tracker import Completed, Listened, PlayCounted, PlayTracker, Started

logger = logging.getLogger(__name__)

UPDATE_INTERVAL = 1 / 10 # the playback bar and synced lyrics; PlaybackInfo redraws only what moved
TRACK_INTERVAL = 1 / 4
PRESIZED_TABS = ("artists", "playlists", "folders", "settings", "about", "statistics") # not Albums, built on its first visit
SETTLE_DELAY = 0.3 # seconds without a new widget build before the library is frozen out of the garbage collector's walk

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
    now_playing: Song | None = None # the song in the player, set by SongTable.play_song

    def __init__(self):
        super().__init__()
        self.app.ap.set_volume(self.app.cf.volume)
        self.app.ap.toggle_loop(self.app.cf.loop)
        self.tracker = PlayTracker()
        self.shuffler = Shuffler()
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
        yield StableFooter()
    def on_mount(self):
        self.ui_timer = self.set_interval(UPDATE_INTERVAL, self.update_ui, pause=True)
        self.set_interval(TRACK_INTERVAL, self.track_playback) # ui_timer pauses during seeks, so it can't drive this
        self.query_one(PlaybackInfo).update_controls(self.app.cf.volume, self.app.cf.loop, self.app.cf.shuffle)
        self.call_after_refresh(self.restore_session) # once the songs table has its rows
        self.call_after_refresh(self.lay_out_tabs) # once every page has mounted
        self.settle()
    def lay_out_tabs(self):
        """Lay out each tab once with nothing drawn, so its first visit costs no more than a later one. A tab's first
        layout sizes each widget in it for the first time, and each first size asks for another pass of the whole
        screen: 100-300 ms on the first visit to Settings or About. Textual lays out only what it shows, and in a batch
        it lays out nothing, so this calls its private _refresh_layout: tests cover it on the pinned version."""
        tabs = self.query_one(TabbedContent)
        shown = tabs.active
        with self.app.batch_update(): # the tab shown stays on screen throughout
            for tab in PRESIZED_TABS:
                tabs.active = tab
                self._refresh_layout(self.size) # sizes each widget, which asks for a pass
                self._refresh_layout(self.size) # that pass
            tabs.active = shown
            self._refresh_layout(self.size)
    async def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated):
        if event.pane.id == "albums": # as well as on its show event, which Textual can lose
            await self.query_one("#albums_grid", AlbumsGrid).show_albums()
    _settle_asks = 0
    _settle_thaw = False
    def settle(self, thaw: bool = True):
        """Take the library out of the garbage collector's walk once building has gone quiet: on startup, after an import
        and after the albums grid builds. Asks made within SETTLE_DELAY of each other share one collection. thaw=False
        is for a build that only added widgets: what is frozen stays frozen, and only the new objects are walked."""
        self._settle_asks += 1
        self._settle_thaw = self._settle_thaw or thaw
        self.set_timer(SETTLE_DELAY, partial(self._freeze, self._settle_asks))
    def _freeze(self, ask: int):
        if ask == self._settle_asks: # a later ask has its own timer
            thaw, self._settle_thaw = self._settle_thaw, False
            freeze_long_lived(thaw)
    def restore_session(self):
        """Bring back the song and position from the last quit (startup.remember), playing only if startup.resume."""
        cf = self.app.cf
        try:
            song_id, position = int(cf.last_song_id), float(cf.last_position)
        except (TypeError, ValueError): # config.toml edited by hand
            return
        if not cf.remember or not song_id or position < 0:
            return
        song = self.app.db.get_song(song_id)
        if song is None: # removed from the library since
            return
        table = self.query_one(SongsView)
        if str(song.id) in table.rows:
            table.move_cursor(row=table.get_row_index(str(song.id)), animate=False)
        table.play_song(song, position, paused=not cf.resume)
    def save_session(self):
        """On quit: keep the song and position for the next launch, or forget them when remember is off."""
        song, ap = self.now_playing, self.app.ap
        if self.app.cf.remember and song is not None:
            self.app.cf.save_session(song.id, float(ap.current_time) if ap.active else 0.0)
        else:
            self.app.cf.save_session(0, 0.0)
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
        if self.app.cf.shuffle:
            if self.now_playing is not None: # it may have been picked from the list, not by shuffle
                self.shuffler.played(self.now_playing.id)
            song_id = self.shuffler.back()
            if song_id is not None:
                self.play_by_id(table, song_id)
                return
        table.move_cursor(row=table.cursor_row - 1, animate=False)
        table.action_select_cursor()
    def action_next(self):
        table = self.query_one(SongsView)
        if self.app.cf.shuffle:
            if self.now_playing is not None:
                self.shuffler.played(self.now_playing.id)
            song_id = self.shuffler.next(table.listed_songs(), self.app.cf.shuffle_algorithm)
            if song_id is not None:
                self.play_by_id(table, song_id)
            return
        table.move_cursor(row=table.cursor_row + 1, animate=True)
        table.action_select_cursor()
    def play_by_id(self, table: SongsView, song_id: int):
        """Play a song, with the cursor on its row if the table lists it."""
        if str(song_id) in table.rows:
            table.move_cursor(row=table.get_row_index(str(song_id)), animate=True)
            table.action_select_cursor()
        elif (song := self.app.db.get_song(song_id)) is not None: # hidden by a search since it played
            table.play_song(song)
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
            self.post_message(AppExit()) # the orchestrator saves the session first
    def track_playback(self):
        ap = self.app.ap
        ended = False
        # current_time first: it drops to 0 when a song ends, and must not be mistaken for a loop
        for event in self.tracker.tick(position=ap.current_time, playing=ap.playing, active=ap.active, now=monotonic()):
            if isinstance(event, Started): # nothing to save
                continue
            if isinstance(event, Completed): # Discord's progress bar runs on timestamps, so move it when the pass ends
                if ap.active:
                    self.app.rp.seek(ap.current_time) # looped back to the start
                else:
                    ended = True
            self.count_event(event)
        if ended and not self.play_next_at_end():
            self.app.rp.stop()
    def play_next_at_end(self) -> bool:
        """A song played to its end (loop off): start the next one as F2 does, except after the last row with shuffle off.
        True if one is starting, which updates Discord itself."""
        table = self.query_one(SongsView)
        if self.app.cf.shuffle:
            moving_on = table.row_count > 0
        else:
            moving_on = table.cursor_row < table.row_count - 1 # F2 on the last row plays it again
        if moving_on:
            self.action_next()
        return moving_on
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
