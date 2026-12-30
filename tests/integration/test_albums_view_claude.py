from textual.containers import Container
from textual.coordinate import Coordinate
from textual.widgets import ContentSwitcher, DataTable, Static, TabbedContent, TabPane

import pytest

from app.ui.pages.albums import AlbumsPage, AlbumsGrid, AlbumsWidget, AlbumsDetails
from app.core.models import Album, Song
from just_playback.playback import MiniaudioError


def make_albums(n):
    return [Album(id=i, name=f"Album {i}", artist="Artist", year=2000 + i) for i in range(1, n + 1)]


def make_song(song_id, **overrides):
    defaults = dict(
        title="Test Title", artist="Test Artist", album="Test Album", album_artist="Test Artist",
        track_number=1, plays=0, completions=0, duration=100.0, filepath=f"/music/{song_id}.mp3",
        year=None, artist_ids=[],
    )
    defaults.update(overrides)
    return Song(id=song_id, **defaults)


class TestAlbumsGridNavigation:
    """AlbumsGrid.action_navigate's wraparound math was worked through by
    hand first, then verified against the real widget across n = 1, 4-11
    (GRID_SIZE=5). The formula for wrapping "up" from row 0 is:
        final = start_col + GRID_SIZE * ((n // GRID_SIZE) - 1)
    which only lands on the true last row's matching column when n is an
    exact multiple of GRID_SIZE. For any other n it's either a no-op
    (5 <= n <= 9: always cancels back to start_col, regardless of
    column), silently corrupts current_index into a negative number that
    happens to focus an unrelated widget via Python's own negative-index
    wraparound (0 < n < GRID_SIZE, column > 0), or crashes outright
    (0 < n < GRID_SIZE, column 0, where the resulting negative index is
    out of range even via negative indexing).
    """
    async def test_focusing_a_grid_with_no_albums_does_nothing(self, make_harness_app, fake_db):
        # an empty library, or a grid not built yet: it used to crash on self.children[self.current_index]
        fake_db.get_all_albums.return_value = []
        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.query_one(AlbumsGrid).focus()
            await pilot.pause()
            assert app.query_one(AlbumsGrid).has_focus
    async def test_up_from_top_row_crashes_when_library_smaller_than_grid_width(self, make_harness_app, fake_db):
        # n=1: only one album total, in column 0. Pressing Up computes
        # current_index = 0 - 5 = -5, and the "undo the wraparound"
        # correction (len(children)//GRID_SIZE)*GRID_SIZE = (1//5)*5 = 0
        # does nothing, leaving -5 -- invalid even as a negative index
        # into a 1-element list.
        fake_db.get_all_albums.return_value = make_albums(1)
        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            grid = app.query_one(AlbumsGrid)
            await pilot.pause()
            with pytest.raises(IndexError):
                grid.action_navigate(0, -1)
    async def test_up_from_top_row_silently_corrupts_index_on_partial_first_row(self, make_harness_app, fake_db):
        # n=4: same undo-correction is 0 again ((4//5)*5 == 0), but for
        # columns 1-3 the resulting negative index (-4, -3, -2) happens to
        # be a *valid* negative Python list index into a 4-element list,
        # so instead of crashing it silently focuses a semantically
        # unrelated widget and leaves current_index negative going forward.
        fake_db.get_all_albums.return_value = make_albums(4)
        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            grid = app.query_one(AlbumsGrid)
            await pilot.pause()
            grid.current_index = 1
            grid.action_navigate(0, -1)
            assert grid.current_index == -4
    @pytest.mark.parametrize("n", [6, 7, 8, 9])
    async def test_up_from_top_row_is_always_a_no_op_for_partial_second_row(self, make_harness_app, fake_db, n):
        # For 5 <= n <= 9, n // GRID_SIZE == 1, so the wraparound formula
        # always cancels back to start_col regardless of which column --
        # pressing Up from the top row never actually reaches the
        # (partial) second row, for any album count in this range.
        fake_db.get_all_albums.return_value = make_albums(n)
        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            grid = app.query_one(AlbumsGrid)
            await pilot.pause()
            for col in range(min(n, grid.GRID_SIZE)):
                grid.current_index = col
                grid.action_navigate(0, -1)
                assert grid.current_index == col
    async def test_down_navigation_never_crashes_even_on_partial_grids(self, make_harness_app, fake_db):
        # Contrast with Up: the "down" boundary check uses a plain
        # positive modulo (current_index % GRID_SIZE), which is always
        # safe -- confirmed no crash or corruption for any column on a
        # partial grid, unlike Up.
        fake_db.get_all_albums.return_value = make_albums(4)
        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            grid = app.query_one(AlbumsGrid)
            await pilot.pause()
            for col in range(4):
                grid.current_index = col
                grid.action_navigate(0, 1)
                assert grid.current_index == col  # stuck, but safely so
    async def test_up_and_down_wraparound_works_correctly_for_exact_multiple(self, make_harness_app, fake_db):
        # The one case the feature actually works as designed: when the
        # album count is an exact multiple of GRID_SIZE, both directions
        # wrap to the matching column in the other row.
        fake_db.get_all_albums.return_value = make_albums(10)
        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            grid = app.query_one(AlbumsGrid)
            await pilot.pause()
            for col in range(5):
                grid.current_index = col
                grid.action_navigate(0, -1)
                assert grid.current_index == col + 5
                grid.current_index = col + 5
                grid.action_navigate(0, 1)
                assert grid.current_index == col
    async def test_horizontal_navigation_wraps_within_row(self, make_harness_app, fake_db):
        fake_db.get_all_albums.return_value = make_albums(5)
        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            grid = app.query_one(AlbumsGrid)
            await pilot.pause()
            grid.current_index = 4
            grid.action_navigate(1, 0)
            assert grid.current_index == 0
            grid.current_index = 0
            grid.action_navigate(-1, 0)
            assert grid.current_index == 4


class _AlbumsInATab(Container):
    """The Albums page behind a second tab, as in MainScreen, where Songs shows first."""
    def compose(self):
        with TabbedContent(initial="songs"):
            with TabPane("Songs", id="songs"):
                yield Static("songs")
            with TabPane("Albums", id="albums"):
                yield AlbumsPage()


class TestAlbumsGridBuildsWhenShown:
    # hundreds of album widgets slow every screen operation, even behind a hidden tab
    async def test_the_grid_is_built_only_when_its_tab_is_first_shown(self, make_harness_app, fake_db):
        fake_db.get_all_albums.return_value = make_albums(7)
        app = make_harness_app(_AlbumsInATab(), db=fake_db)
        async with app.run_test() as pilot:
            await pilot.pause()
            assert len(app.query(AlbumsWidget)) == 0
            settled = []
            app.screen.settle = lambda thaw=True: settled.append((len(app.query(AlbumsWidget)), thaw))

            app.query_one(TabbedContent).active = "albums"
            await pilot.pause()
            await pilot.pause()
            assert len(app.query(AlbumsWidget)) == 7
            assert settled == [(7, False)]  # then frozen out of the garbage collector's walk, keeping what is frozen
    async def test_a_refresh_while_hidden_waits_until_the_tab_is_shown_again(self, make_harness_app, fake_db):
        fake_db.get_all_albums.return_value = make_albums(3)
        app = make_harness_app(_AlbumsInATab(), db=fake_db)
        async with app.run_test() as pilot:
            tabs = app.query_one(TabbedContent)
            tabs.active = "albums"
            await pilot.pause()
            await pilot.pause()
            tabs.active = "songs"
            await pilot.pause()

            app.query_one(AlbumsGrid).albums = make_albums(5)
            await pilot.pause()
            assert len(app.query(AlbumsWidget)) == 3
            tabs.active = "albums"
            await pilot.pause()
            await pilot.pause()
            assert len(app.query(AlbumsWidget)) == 5
    async def test_a_refresh_while_shown_rebuilds_at_once(self, make_harness_app, fake_db):
        fake_db.get_all_albums.return_value = make_albums(3)
        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            await pilot.pause()
            app.query_one(AlbumsGrid).albums = make_albums(4)
            await pilot.pause()
            await pilot.pause()
            assert len(app.query(AlbumsWidget)) == 4
    async def test_each_album_is_one_widget_showing_its_name_artist_and_year(self, make_harness_app, fake_db):
        fake_db.get_all_albums.return_value = [Album(id=1, name="My [Album]", artist="My Artist", year=2020)]
        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            await pilot.pause()
            widget = app.query_one(AlbumsWidget)
            assert len(widget.children) == 0
            assert str(widget.render()).splitlines()[1:] == ["My [Album]", "My Artist", "2020"]  # under the colour block


class TestAlbumsWidgetSelection:
    async def test_selecting_an_album_switches_to_details_and_populates_it(self, make_harness_app, fake_db):
        album = Album(id=1, name="My Album", artist="My Artist", year=2020, tracks=1, duration=100.0)
        fake_db.get_all_albums.return_value = [album]
        fake_db.get_album.return_value = album
        fake_db.get_songs_from_album.return_value = []

        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            widget = app.query_one(AlbumsWidget)
            widget.action_select()
            await pilot.pause()

            switcher = app.query_one("#albums_switcher", ContentSwitcher)
            assert switcher.current == "albums_details"
            details = app.query_one(AlbumsDetails)
            assert details.query_one("#album_name").content == "My Album"
            assert details.query_one("#album_artist").content == "My Artist"
    async def test_on_click_triggers_the_same_selection_as_enter(self, make_harness_app, fake_db):
        album = Album(id=1, name="Clicked Album", artist="Artist", year=2020, tracks=0, duration=0.0)
        fake_db.get_all_albums.return_value = [album]
        fake_db.get_album.return_value = album
        fake_db.get_songs_from_album.return_value = []

        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            widget = app.query_one(AlbumsWidget)
            widget.on_click()
            await pilot.pause()
            switcher = app.query_one("#albums_switcher", ContentSwitcher)
            assert switcher.current == "albums_details"


class TestAlbumsDetails:
    async def test_selecting_a_song_row_plays_it_and_updates_playback_info(self, make_harness_app, fake_db, fake_ap, fake_rp):
        from app.ui.pages.songs import PlaybackInfo

        album = Album(id=1, name="Album", artist="Artist", year=2020, tracks=1, duration=100.0)
        song = make_song(1, title="Album Track", plays=2, filepath="/music/track.mp3")
        fake_db.get_all_albums.return_value = [album]
        fake_db.get_album.return_value = album
        fake_db.get_songs_from_album.return_value = [song]
        fake_db.get_song.return_value = song

        app = make_harness_app(AlbumsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
        async with app.run_test() as pilot:
            widget = app.query_one(AlbumsWidget)
            widget.action_select()
            await pilot.pause()

            table = app.query_one("#album_songs", DataTable)
            table.move_cursor(row=0)
            await pilot.pause()
            table.action_select_cursor()
            await pilot.pause()

            fake_ap.play.assert_called_once_with("/music/track.mp3", 0.0, False)
            fake_rp.update.assert_called_once_with(song, 0.0)
            assert app.screen.ui_timer.resume_calls == 1
            assert table.get_cell_at(Coordinate(0, 2)) == 2  # selecting doesn't count a play
            info = app.screen.query_one(PlaybackInfo)
            assert info.query_one("#song_name").content == "Album Track"
    async def test_miniaudio_error_is_caught_not_raised(self, make_harness_app, fake_db, fake_ap, fake_rp):
        album = Album(id=1, name="Album", artist="Artist", year=2020, tracks=1, duration=100.0)
        song = make_song(1)
        fake_db.get_all_albums.return_value = [album]
        fake_db.get_album.return_value = album
        fake_db.get_songs_from_album.return_value = [song]
        fake_db.get_song.return_value = song
        fake_ap.play.side_effect = MiniaudioError()

        app = make_harness_app(AlbumsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
        async with app.run_test() as pilot:
            widget = app.query_one(AlbumsWidget)
            widget.action_select()
            await pilot.pause()

            table = app.query_one("#album_songs", DataTable)
            table.move_cursor(row=0)
            await pilot.pause()
            table.action_select_cursor()  # should not raise
            await pilot.pause()
            assert app.screen.ui_timer.resume_calls == 1
    async def test_a_removed_song_says_so_instead_of_playing(self, make_harness_app, fake_db, fake_ap, fake_rp):
        album = Album(id=1, name="Album", artist="Artist", year=2020, tracks=1, duration=100.0)
        fake_db.get_all_albums.return_value = [album]
        fake_db.get_album.return_value = album
        fake_db.get_songs_from_album.return_value = [make_song(1)]
        fake_db.get_song.return_value = None  # removed since the album was opened

        app = make_harness_app(AlbumsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
        async with app.run_test() as pilot:
            app.query_one(AlbumsWidget).action_select()
            await pilot.pause()
            table = app.query_one("#album_songs", DataTable)
            table.move_cursor(row=0)
            await pilot.pause()
            table.action_select_cursor()
            await pilot.pause()
            assert not fake_ap.play.called
            assert [n.message for n in app._notifications] == ["This song is no longer in the library."]
    async def test_return_action_switches_back_to_grid(self, make_harness_app, fake_db):
        album = Album(id=1, name="Album", artist="Artist", year=2020, tracks=0, duration=0.0)
        fake_db.get_all_albums.return_value = [album]
        fake_db.get_album.return_value = album
        fake_db.get_songs_from_album.return_value = []

        app = make_harness_app(AlbumsPage(), db=fake_db)
        async with app.run_test() as pilot:
            widget = app.query_one(AlbumsWidget)
            widget.action_select()
            await pilot.pause()
            details = app.query_one(AlbumsDetails)
            details.action_return()
            await pilot.pause()
            switcher = app.query_one("#albums_switcher", ContentSwitcher)
            assert switcher.current == "albums_grid"
