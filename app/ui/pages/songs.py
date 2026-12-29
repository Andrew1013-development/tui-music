from contextlib import nullcontext
from datetime import datetime
from functools import partial
from logging import getLogger

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.style import Style
from textual.containers import Horizontal, HorizontalGroup, Vertical, VerticalScroll
from textual.widgets import Input, DataTable, Label, ProgressBar, Static, ContentSwitcher
from textual.coordinate import Coordinate
from textual.fuzzy import Matcher
from textual.reactive import reactive
from textual.content import Content

from app.ui.components.song_table import SongTable
from app.ui.modals import PropertiesModal, ContextMenu

from app.core.models import Song
from app.core.helpers import format_time
from app.core.online.lrc import LRC, LRCLyric

logger = getLogger(__name__)

SEARCH_DELAY = 0.15 # seconds after the last keystroke: each search rebuilds the song table

class SongsPage(Vertical):
    BINDINGS = [
        Binding("l", "lyrics", "Lyrics"),
    ]
    _keystrokes = 0

    def compose(self) -> ComposeResult:
        yield SongsSearch(id="songs_search")
        with ContentSwitcher(initial="songs_view", id="random_switcher"):
            yield SongsView(id="songs_view")
            yield LyricsView(id="lyrics_view")
    @on(Input.Changed, "#songs_search")
    def filter_songs(self, event: Input.Changed):
        self._keystrokes += 1
        self.set_timer(SEARCH_DELAY, partial(self.search_songs, self._keystrokes, event.value))
    def search_songs(self, keystroke: int, query: str):
        if keystroke == self._keystrokes: # a later keystroke has its own timer
            self.query_one("#songs_view", SongsView).search_query = query
    def action_lyrics(self):
        switcher = self.query_one(ContentSwitcher)
        if switcher.current == "songs_view":
            switcher.current = "lyrics_view"
        else:
            switcher.current = "songs_view"
            self.focus()

class SongsSearch(Input):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.placeholder = "Search for a song here..."

class SongsView(SongTable):
    HEADERS = (
        ("Title", 40), ("Artist", 25), ("Album", 25), ("Year", 4), ("Plays", 5), ("Duration", 8)
    )
    BINDINGS = [
        Binding("1", "rewind", "Rewind"),
        Binding("2", "fast_forward", "Fast forward"),
        Binding("q", "queue", "Queue"),
        Binding("m", "menu", "Menu"),
    ]
    
    songs: reactive[list[Song]] = reactive([])
    search_query: reactive[str] = reactive("")
    shown_query: str = "" # the search the rows show: scoring runs in a thread, so it can lag search_query

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._plain_cells: dict[int, tuple[Content, Content, Content]] = {} # title, artist, album per song id, unsearched
    def on_mount(self) -> None:
        for name, width in self.HEADERS:
            self.add_column(name, width=width, key=name)
        self.cursor_type = "row"
        self.fixed_columns = 1
        self.songs = self.app.db.get_all_songs()
    def play_song(self, song: Song, position: float = 0.0, paused: bool = False):
        super().play_song(song, position, paused)
        self.update_lyrics(song)
    def listed_songs(self) -> list[Song]:
        """The songs the table shows (a search narrows them), in its order."""
        by_key = {str(song.id): song for song in self.songs}
        return [by_key[row.key.value] for row in self.ordered_rows if row.key.value in by_key] # a refresh's search may not have shown yet
    def action_rewind(self):
        self.screen.ui_timer.pause()
        self.app.ap.seek(-self.app.cf.playback_interval)
        self.screen.tracker.seeked(self.app.ap.current_time)
        self.app.rp.seek(self.app.ap.current_time)
        self.screen.ui_timer.resume()
    def action_fast_forward(self):
        self.screen.ui_timer.pause()
        self.app.ap.seek(self.app.cf.playback_interval)
        self.screen.tracker.seeked(self.app.ap.current_time)
        self.app.rp.seek(self.app.ap.current_time)
        self.screen.ui_timer.resume()
    def action_menu(self):
        self.app.push_screen(
            ContextMenu(
                self.cursor_row - int(self.scroll_y), 
                self.coordinate_to_cell_key(Coordinate(self.cursor_row, 0)).row_key.value
            )
        )
    def watch_songs(self):
        self._plain_cells.clear()
        self.update_view(keep_cursor=True)
    def watch_search_query(self):
        self.update_view() # a new search starts at the top
    def update_song(self, song: Song):
        # keep the snapshot in step, or the next search would bring back the old counts
        for index, old in enumerate(self.songs):
            if old.id == song.id:
                self.songs[index] = song
        super().update_song(song)
    def update_view(self, keep_cursor: bool = False):
        if self.search_query:
            self.score_songs(self.search_query, self.songs, keep_cursor)
        else:
            self.show_rows("", self.songs, [(song, *self.plain_cells(song)) for song in self.songs], keep_cursor)
    def plain_cells(self, song: Song) -> tuple[Content, Content, Content]:
        """Kept per song, so clearing a search doesn't make three new Content objects for every song again."""
        cells = self._plain_cells.get(song.id)
        if cells is None:
            cells = self._plain_cells[song.id] = (Content.from_text(song.title), Content.from_text(song.artist), Content.from_text(song.album))
        return cells
    @work(thread=True, exclusive=True, group="song_search")
    def score_songs(self, query: str, songs: list[Song], keep_cursor: bool):
        """In a thread, so typing never blocks scrolling. The rows go in on the main thread."""
        matcher = Matcher(query, match_style=Style(bold=True, underline=True))
        results = []
        for song in songs:
            title_score = matcher.match(song.title) + (query in song.title) * 100.0
            artist_score = matcher.match(song.artist) + (query in song.artist) * 100.0
            album_score = matcher.match(song.album) + (query in song.album) * 100.0
            search_score = title_score * 4 + artist_score * 2 + album_score
            if search_score > 0:
                results.append((search_score, song))
        results.sort(key=lambda x: x[0], reverse=True)
        rows = [(song, matcher.highlight(song.title), matcher.highlight(song.artist), matcher.highlight(song.album)) for _, song in results]
        self.app.call_from_thread(self.show_rows, query, songs, rows, keep_cursor)
    def show_rows(self, query: str, songs: list[Song], rows: list[tuple[Song, Content, Content, Content]], keep_cursor: bool = False):
        """Put in the rows a search of songs found, unless a newer search or a refresh started meanwhile: thread workers can't be stopped."""
        if query != self.search_query or songs is not self.songs:
            return
        with self.keep_cursor() if keep_cursor else nullcontext():
            self.clear()
            for song, title, artist, album in rows:
                self.add_row(title, artist, album, song.year, song.plays, format_time(song.duration), key=str(song.id))
        self.shown_query = query
    @work(exclusive=True, thread=True)
    def update_lyrics(self, song: Song):
        lyrics_view = self.screen.query_one(LyricsView)
        if not self.app.cf.lrc: # the user turned lyrics off: send nothing to lrclib.net
            self.app.call_from_thread(lyrics_view.update_lyrics, [], LyricsView.OFF)
            return
        parsed_lyrics, plain_lyrics = [], []
        try:
            raw_lyrics = LRC.get_lyrics(song.title, song.artist, song.album, song.duration)
            parsed_lyrics = LRC.parse_lyrics(raw_lyrics)
            if not parsed_lyrics and raw_lyrics.strip(): # LRCLIB has only plain lyrics for this song
                plain_lyrics = raw_lyrics.strip().splitlines()
        except Exception as e:
            logger.debug(e)
        self.app.call_from_thread(lyrics_view.update_lyrics, parsed_lyrics, plain=plain_lyrics)
        
class LyricsView(VerticalScroll):
    NOT_FOUND = "No lyrics found."
    OFF = "Lyrics are off. Turn on LRCLIB in Settings to fetch them."

    current_index: reactive[int] = reactive(-1)
    lyrics: list[LRCLyric] = [] # synced lines, highlighted as the song plays
    plain: list[str] = [] # shown as they are when there are no synced lines
    empty_message: str = NOT_FOUND

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
    def compose(self) -> ComposeResult:
        # markup off: lyrics such as "[Chorus]" are text, not Textual markup
        if self.lyrics:
            for line in self.lyrics:
                yield Label(line.lyric, markup=False, classes="lyrics_label upcoming")
        elif self.plain:
            for line in self.plain:
                yield Label(line or " ", markup=False, classes="lyrics_label plain") # " " keeps the blank line between verses
        else:
            yield Label(self.empty_message)
    def update_time(self, current_time: float):
        if not self.lyrics or not self.is_on_screen: # a highlight restyles labels and lays out the screen again
            return
        active_index = -1
        for line in self.lyrics:
            if current_time < line.time:
                break
            active_index = line.index
        if self.current_index != active_index:
            self.current_index = active_index
    async def update_lyrics(self, lyrics: list[LRCLyric], empty_message: str = NOT_FOUND, plain: list[str] | None = None):
        self.lyrics = lyrics
        self.plain = plain or []
        self.empty_message = empty_message
        self.current_index = -1
        
        await self.recompose()
    def watch_current_index(self, old_index: int, new_index: int):
        if new_index == -1:
            return
        lines = self.query(Label)
        for i in range(new_index + 1, old_index + 1): # rewound past them
            lines[i].remove_class("past", "present")
            lines[i].add_class("future")
        for i in range(max(old_index, 0), new_index): # every line passed, including any a seek or hidden ticks skipped
            lines[i].remove_class("future", "present")
            lines[i].add_class("past")
        lines[new_index].remove_class("past", "future")
        lines[new_index].add_class("present")

class PlaybackInfo(Vertical):
    _song: Song
    _shown_time: str | None = None # what the time label and the bar show, so a tick that changes neither redraws nothing
    _shown_step: float | None = None

    def compose(self) -> ComposeResult:
        # row 1: song progress bar (replacing border from last PlaybackInfo)
        yield ProgressBar(total=100, show_bar=True, show_percentage=False, show_eta=False, id="song_progress")
        # row 2: song playback / controls
        with Horizontal():
            # column 1: playback information
            with Vertical(id="playback_info"):
                with Horizontal():
                    yield Label("--:--:--", id="song_playtime")
                    yield Label(" / ")
                    yield Label("--:--:--", id="song_length")
            # column 2: song information
            with Vertical(id="song_info"):
                yield Label("----", id="song_name")
                with Horizontal():
                    yield Label("----", id="song_artist")
                    yield Label(" • ")
                    yield Label("----", id="song_album")
                    yield Label(" • ")
                    yield Label(str(datetime.today().date().strftime("%A, %B %d, %Y")), id="song_year")
            # column 3: playback controls
            with Vertical(id="playback_controls"):
                with Horizontal():
                    yield Label(id="volume_display")
                with Horizontal():
                    yield Label("Loop: off", id="loop")
                    yield Label(" | ")
                    yield Label("Shuffle: off", id="shuffle")
    def update_progress(self, progress: float) -> None:
        """Every playback tick: redraw only what moved, since each update sends a frame to the terminal."""
        playtime = format_time(progress)
        if playtime != self._shown_time:
            self._shown_time = playtime
            self.query_one("#song_playtime", Label).update(playtime)
        bar = self.query_one("#song_progress", ProgressBar)
        half_cells = bar.query_one("#bar").size.width * 2 # the bar draws half cells
        step = int(progress / bar.total * half_cells) if bar.total and half_cells else progress
        if step != self._shown_step:
            self._shown_step = step
            bar.update(progress=progress)
    def update_info(self, song: Song) -> None:
        self._song = song
        self._shown_time = self._shown_step = None
        self.query_one("#song_name", Label).update(song.title)
        self.query_one("#song_playtime", Label).update(format_time(h=(song.duration >= 3600.0)))
        self.query_one("#song_length", Label).update(format_time(song.duration))
        self.query_one("#song_artist", Label).update(song.artist if song.artist else "----")
        self.query_one("#song_album", Label).update(song.album if song.album else "----")
        self.query_one("#song_year", Label).update(str(song.year) if song.year else "----")
        self.query_one("#song_progress", ProgressBar).update(progress=0.0, total=song.duration)
    def update_controls(self, volume: int, loop: bool, shuffle: bool) -> None:
        self.query_one("#volume_display", Label).update(content=f"{volume}%")
        self.query_one("#loop", Label).update(content=f"Loop: {"on" if loop else "off"}")
        self.query_one("#shuffle", Label).update(content=f"Shuffle: {"on" if shuffle else "off"}")
    