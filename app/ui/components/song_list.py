from collections.abc import Mapping

from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.binding import Binding
from textual.cache import LRUCache
from textual.content import Content
from textual.fuzzy import Matcher
from textual.geometry import Region, Size, Spacing
from textual.scroll_view import ScrollView
from textual.strip import Strip

from ...core.helpers import format_time
from ...core.models import Song
from .song_table import SongPlayer

def highlight(matcher: Matcher, text: str) -> Content:
    """text with the characters the search matched in the match style. Matcher.highlight reads text as markup, which
    drops anything in square brackets, as in "[Live] Glass"."""
    content = Content(text)
    score, offsets = matcher.fuzzy_search.match(matcher.query, text)
    if score:
        for offset in offsets:
            if not text[offset].isspace():
                content = content.stylize(matcher.match_style, offset, offset + 1)
    return content

class SongList(SongPlayer, ScrollView, can_focus=True):
    """A list of songs drawn a line at a time from a list of Song, so showing, filtering or refreshing 10,000 songs is
    replacing a list: the work depends on the rows on screen, not the size of the library. It looks and moves like the
    DataTable it replaced (its style classes, a fixed first column, a row cursor, its keys), and keeps the part of
    DataTable's interface the app uses: cursor_row, move_cursor, rows, get_row_index, row_count, get_cell and
    action_select_cursor."""

    COLUMNS = (("Title", 40), ("Artist", 25), ("Album", 25), ("Year", 4), ("Plays", 5), ("Duration", 8))
    FIXED_COLUMNS = 1 # stay put when scrolled sideways
    PADDING = 1 # cells on each side of a column
    BINDINGS = [
        Binding("enter", "select_cursor", "Select", show=False),
        Binding("up", "cursor_up", "Cursor up", show=False),
        Binding("down", "cursor_down", "Cursor down", show=False),
        Binding("right", "cursor_right", "Cursor right", show=False),
        Binding("left", "cursor_left", "Cursor left", show=False),
        Binding("pageup", "page_up", "Page up", show=False),
        Binding("pagedown", "page_down", "Page down", show=False),
        Binding("ctrl+home", "scroll_top", "Top", show=False),
        Binding("ctrl+end", "scroll_bottom", "Bottom", show=False),
        Binding("home", "scroll_home", "Home", show=False),
        Binding("end", "scroll_end", "End", show=False),
    ]
    COMPONENT_CLASSES = {
        "datatable--cursor",
        "datatable--hover",
        "datatable--fixed",
        "datatable--fixed-cursor",
        "datatable--header",
        "datatable--header-hover",
    }
    DEFAULT_CSS = """
    SongList {
        background: $surface;
        color: $foreground;
        height: auto;
        max-height: 100%;

        &:focus {
            background-tint: $foreground 5%;
            & > .datatable--cursor {
                background: $block-cursor-background;
                color: $block-cursor-foreground;
                text-style: $block-cursor-text-style;
            }
            & > .datatable--header {
                background-tint: $foreground 5%;
            }
            & > .datatable--fixed-cursor {
                color: $block-cursor-foreground;
                background: $block-cursor-background;
            }
        }
        & > .datatable--header {
            text-style: bold;
            background: $panel;
            color: $foreground;
        }
        &:ansi > .datatable--header {
            background: ansi_bright_blue;
            color: ansi_default;
        }
        & > .datatable--fixed {
            background: $secondary-muted;
            color: $foreground;
        }
        & > .datatable--cursor {
            background: $block-cursor-blurred-background;
            color: $block-cursor-blurred-foreground;
            text-style: $block-cursor-blurred-text-style;
        }
        & > .datatable--fixed-cursor {
            background: $block-cursor-blurred-background;
            color: $foreground;
        }
        & > .datatable--header-hover {
            background: $accent 30%;
        }
        & > .datatable--hover {
            background: $block-hover-background;
        }
    }
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._listed: list[Song] = []
        self._row_of: dict[str, int] = {} # song id, as a string like DataTable's row keys, to its row
        self._matcher: Matcher | None = None # the search that listed these songs, if one did
        self._names: dict[int, tuple[Content, Content, Content]] = {} # title, artist, album per song id, made when drawn
        self._lines: LRUCache[tuple, Strip] = LRUCache(1000) # drawn rows, by all that sets their look: a scroll shows rows already drawn
        self._cursor_row = 0
        self._hover_row = 0
        self._show_hover = False # only once the mouse moves; a key hides it again, as in DataTable
        self._widths = [width + 2 * self.PADDING for _, width in self.COLUMNS]
        self._fixed_width = sum(self._widths[:self.FIXED_COLUMNS])
        self._labels = [Content(name) for name, _ in self.COLUMNS]
        self.set_reactive(ScrollView.virtual_size, Size(sum(self._widths), 1)) # the header

    @property
    def cursor_row(self) -> int:
        return self._cursor_row
    @property
    def cursor_song(self) -> Song | None:
        return self._listed[self._cursor_row] if self._listed else None
    @property
    def row_count(self) -> int:
        return len(self._listed)
    @property
    def rows(self) -> Mapping[str, int]:
        """Each listed song's row, by song id as a string."""
        return self._row_of
    def get_row_index(self, row_key: str) -> int:
        return self._row_of[row_key]
    def get_cell(self, row_key: str, column: str):
        song = self._listed[self._row_of[row_key]]
        values = (song.title, song.artist, song.album, song.year, song.plays, format_time(song.duration))
        return values[[name for name, _ in self.COLUMNS].index(column)]
    def listed_songs(self) -> list[Song]:
        return list(self._listed)
    def set_rows(self, songs: list[Song], matcher: Matcher | None = None, keep_cursor: bool = False):
        """List songs in this order, their names highlighted where matcher matched. With keep_cursor the cursor stays on
        its song if it is still listed, and the list where it was; otherwise both go back to the top."""
        kept = self.cursor_song if keep_cursor else None
        self._listed = songs
        self._row_of = {str(song.id): row for row, song in enumerate(songs)}
        self._matcher = matcher
        self._names.clear()
        self._lines.clear()
        self._hover_row = 0 # as DataTable's clear() did: under the cursor, until the mouse moves
        self.virtual_size = Size(sum(self._widths), len(songs) + 1)
        if kept is not None and str(kept.id) in self._row_of:
            self._set_cursor(self._row_of[str(kept.id)])
        else:
            self._cursor_row = 0
            self.scroll_to(0, 0, animate=False, force=True)
        self.refresh()
    def update_song(self, song: Song):
        """Show one song's new details, if it is listed."""
        row = self._row_of.get(str(song.id))
        if row is not None:
            self._listed[row] = song
            self._names.pop(song.id, None)
            self._lines.clear()
            self._refresh_row(row)
    def move_cursor(self, *, row: int, animate: bool = False):
        self._set_cursor(row, animate)
    def _set_cursor(self, row: int, animate: bool = False):
        old, self._cursor_row = self._cursor_row, max(0, min(row, len(self._listed) - 1))
        self._refresh_row(old)
        self._refresh_row(self._cursor_row)
        if self._listed:
            # as DataTable did: below the header, and sideways only as far as the fixed column needs
            row_width = sum(self._widths) - self._fixed_width
            region = Region(self.scroll_offset.x + self._fixed_width, self._cursor_row + 1, row_width, 1)
            self.scroll_to_region(region, animate=animate, spacing=Spacing(1, 0, 0, self._fixed_width), force=True)
    def _refresh_row(self, row: int):
        if row == -1: # the header doesn't scroll
            self.refresh(Region(0, 0, self.size.width, 1))
        else:
            self.refresh_lines(row + 1)
    def _hide_hover(self):
        if self._show_hover:
            self._show_hover = False
            self._refresh_row(self._hover_row)

    def notify_style_update(self) -> None:
        super().notify_style_update()
        self._lines.clear() # a theme's colours

    def render_line(self, y: int) -> Strip:
        scroll_x, scroll_y = self.scroll_offset # rounded, as DataTable drew: scroll_x is fractional while scrolling
        row = -1 if y == 0 else scroll_y + y - 1 # -1: the header
        width, base = self.size.width, self.rich_style
        if row >= len(self._listed):
            return Strip.blank(width, base)
        hover = self._show_hover and row == self._hover_row
        cursor = row != -1 and row == self._cursor_row
        key = (row, hover, cursor, width, scroll_x, base) # base: the focus tints the background
        line = self._lines.get(key)
        if line is None:
            line = self._lines[key] = self._draw_row(row, hover, cursor, width, scroll_x, base)
        return line
    def _draw_row(self, row: int, hover: bool, cursor: bool, width: int, scroll_x: int, base: Style) -> Strip:
        component = self.get_component_rich_style
        header = row == -1
        if header:
            values, row_style = self._labels, component("datatable--header")
            fixed_style = row_style
        else:
            values, row_style = self._values(self._listed[row]), base
            fixed_style = component("datatable--fixed")
        fixed, scrolled = [], []
        for column, (value, width_with_padding) in enumerate(zip(values, self._widths)):
            is_fixed = column < self.FIXED_COLUMNS
            pre, post = self._cell_styles(header, is_fixed, hover, cursor)
            padding = Segment(" " * self.PADDING)
            cell = [padding, *value.truncate(width_with_padding - 2 * self.PADDING, pad=True).render_segments(), padding]
            (fixed if is_fixed else scrolled).extend(Segment.apply_style(cell, (fixed_style if is_fixed else row_style) + pre, post))
        rest, _ = self._cell_styles(header, False, hover, cursor)
        scrolled.append(Segment(" " * max(0, width - sum(self._widths[self.FIXED_COLUMNS:])), row_style + rest)) # to the edge
        line = Strip.join([Strip(fixed, self._fixed_width), Strip(scrolled).crop(scroll_x, scroll_x + width - self._fixed_width)])
        return line.adjust_cell_length(width, base).simplify()
    def _values(self, song: Song) -> list[Content]:
        names = self._names.get(song.id)
        if names is None:
            make = Content if self._matcher is None else (lambda text: highlight(self._matcher, text))
            names = self._names[song.id] = (make(song.title), make(song.artist), make(song.album))
        year = "" if song.year is None else str(song.year)
        return [*names, Content(year), Content(str(song.plays)), Content(format_time(song.duration))]
    def _cell_styles(self, header: bool, fixed: bool, hover: bool, cursor: bool) -> tuple[Style, Style]:
        """The cursor's and hover's styles over a cell, as DataTable layered them, and the colours that win over the cell's own."""
        component = self.get_component_rich_style
        style = Style()
        if hover:
            style += component("datatable--hover")
            if header:
                style += component("datatable--header-hover")
        if cursor:
            style += component("datatable--cursor")
            if fixed:
                style += component("datatable--fixed-cursor")
        return style, Style.from_color(style.color, style.bgcolor)

    def _row_at(self, event: events.MouseEvent) -> int | None:
        offset = event.get_content_offset(self)
        if offset is None:
            return None
        row = -1 if offset.y == 0 else self.scroll_offset.y + offset.y - 1
        return row if row < len(self._listed) else None
    def on_mouse_move(self, event: events.MouseMove):
        row = self._row_at(event)
        self._hide_hover()
        if row is not None:
            self._show_hover, self._hover_row = True, row
            self._refresh_row(row)
    def on_leave(self, event: events.Leave):
        self._hide_hover()
    def on_click(self, event: events.Click):
        row = self._row_at(event)
        if row is None or row == -1: # the header does nothing
            return
        if row == self._cursor_row: # a click on the cursor's row plays it
            self._select()
        else:
            self._set_cursor(row, animate=True)
        event.stop()

    def _select(self):
        if self._listed:
            self.play_song(self.app.db.get_song(self._listed[self._cursor_row].id))
    def action_select_cursor(self):
        self._hide_hover()
        self._select()
    def action_cursor_up(self):
        self._hide_hover()
        self._set_cursor(self._cursor_row - 1)
    def action_cursor_down(self):
        self._hide_hover()
        self._set_cursor(self._cursor_row + 1)
    def action_cursor_left(self):
        self._hide_hover()
        self.action_scroll_left()
    def action_cursor_right(self):
        self._hide_hover()
        self.action_scroll_right()
    def action_page_down(self):
        self._hide_hover()
        page = self.scrollable_content_region.height - 1 # below the header
        self.scroll_relative(y=page, animate=False, force=True)
        self._set_cursor(self._cursor_row + page)
    def action_page_up(self):
        self._hide_hover()
        page = self.scrollable_content_region.height - 1
        self.scroll_relative(y=-page, animate=False)
        self._set_cursor(self._cursor_row - page)
    def action_scroll_top(self):
        self._hide_hover()
        self._set_cursor(0)
    def action_scroll_bottom(self):
        self._hide_hover()
        self._set_cursor(len(self._listed) - 1)
    def action_scroll_home(self):
        self._hide_hover()
        self.scroll_x = 0
    def action_scroll_end(self):
        self._hide_hover()
        self.scroll_x = self.max_scroll_x
