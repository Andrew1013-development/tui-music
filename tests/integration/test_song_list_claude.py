"""The songs tab's list (SongList, through SongsView): it draws only the rows on screen, straight from a list of songs,
in DataTable's layout and with its keys, so it replaced the DataTable without anything else changing."""
from unittest.mock import patch

import app.ui.components.song_list as song_list_module
from app.ui.pages.songs import SongsPage, SongsView
from tests.integration.test_songs_view_claude import make_song, search

# DataTable's layout: every column is its width plus a space either side, the first column stays put when scrolled
TITLE, ARTIST, ALBUM, YEAR, PLAYS, DURATION = 42, 27, 27, 6, 7, 10


def cells(line: str, *widths: int) -> list[str]:
    out, x = [], 0
    for width in widths:
        out.append(line[x:x + width])
        x += width
    return out


def song_list(fake_db, songs, make_harness_app, **kwargs):
    fake_db.get_all_songs.return_value = songs
    return make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False, **kwargs)


class TestSongListDrawing:
    async def test_the_header_and_each_row_show_their_columns(self, make_harness_app, fake_db):
        songs = [make_song(1, title="Alpha", artist="Ann", album="First", year=2001, plays=12, duration=65.0)]
        app = song_list(fake_db, songs, make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.pause()
            view = app.query_one(SongsView)
            assert cells(view.render_line(0).text, TITLE, ARTIST, ALBUM, YEAR, PLAYS, DURATION) == [
                " Title".ljust(TITLE), " Artist".ljust(ARTIST), " Album".ljust(ALBUM), " Year ", " Plays ", " Duration "]
            assert cells(view.render_line(1).text, TITLE, ARTIST, ALBUM, YEAR, PLAYS, DURATION) == [
                " Alpha".ljust(TITLE), " Ann".ljust(ARTIST), " First".ljust(ALBUM), " 2001 ", " 12    ", " 1:05     "]
            assert len(view.render_line(1).text) == 160  # the row's style runs to the edge
            assert view.virtual_size.height == 2  # the header and the row
    async def test_a_song_with_no_year_shows_a_blank(self, make_harness_app, fake_db):
        app = song_list(fake_db, [make_song(1, year=None)], make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.pause()
            line = app.query_one(SongsView).render_line(1).text
            assert cells(line, TITLE, ARTIST, ALBUM, YEAR)[3] == " " * YEAR
    async def test_square_brackets_in_names_are_shown_as_typed(self, make_harness_app, fake_db):
        # DataTable read them as style markup: "[Live] Glass" showed as " Glass"
        app = song_list(fake_db, [make_song(1, title="[Live] Glass", artist="Artist [x]", album="[b]OST[/b]")], make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.pause()
            title, artist, album = cells(app.query_one(SongsView).render_line(1).text, TITLE, ARTIST, ALBUM)
            assert (title.strip(), artist.strip(), album.strip()) == ("[Live] Glass", "Artist [x]", "[b]OST[/b]")
            view = app.query_one(SongsView)
            await search(app, pilot, view, "Glass")  # and in search results, highlighted
            line = view.render_line(1)
            assert line.text[:TITLE].strip() == "[Live] Glass"
            assert any(segment.style.bold and segment.style.underline for segment in line.crop(0, TITLE))
    async def test_long_and_wide_names_are_cut_at_their_column(self, make_harness_app, fake_db):
        long = "A Title So Long It Cannot Possibly Fit In Forty Cells"
        wide = "夜に駆ける — 長いタイトルのテスト曲名です、とても長い"  # two cells a character
        app = song_list(fake_db, [make_song(1, title=long), make_song(2, title=wide)], make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.pause()
            view = app.query_one(SongsView)
            assert view.render_line(1).text[:TITLE] == f" {long[:40]} "
            line = view.render_line(2)
            assert line.cell_length == 160
            assert line.crop(0, TITLE).text == " 夜に駆ける — 長いタイトルのテスト曲名で  "  # 39 cells, a space for the half character
    async def test_the_title_column_stays_put_when_scrolled_sideways(self, make_harness_app, fake_db):
        app = song_list(fake_db, [make_song(1, title="Alpha", artist="Ann Artist")], make_harness_app)
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.pause()
            view = app.query_one(SongsView)
            view.scroll_to(x=3, animate=False)
            await pilot.pause()
            line = view.render_line(1).text
            assert line[:TITLE] == " Alpha".ljust(TITLE)
            assert line[TITLE:TITLE + 10] == "n Artist  "  # " Ann Artist" with its first 3 cells scrolled away
            view.scroll_to(x=2.6, animate=False)  # part way through a scroll: drawn at the nearest cell, as DataTable did
            await pilot.pause()
            assert view.render_line(1).text[TITLE:TITLE + 10] == "n Artist  "
    async def test_a_window_narrower_than_the_title_column_shows_the_start_of_the_title(self, make_harness_app, fake_db):
        app = song_list(fake_db, [make_song(1, title="A Title Wider Than This Window Is")], make_harness_app)
        async with app.run_test(size=(30, 20)) as pilot:
            await pilot.pause()
            view = app.query_one(SongsView)
            line = view.render_line(1)
            assert line.cell_length == view.size.width
            assert line.text == " A Title Wider Than This Window Is"[:view.size.width]
    async def test_the_header_stays_on_top_when_scrolled_down(self, make_harness_app, fake_db):
        songs = [make_song(i, title=f"Song {i:02}") for i in range(1, 51)]
        app = song_list(fake_db, songs, make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.pause()
            view = app.query_one(SongsView)
            view.scroll_to(y=10, animate=False)
            await pilot.pause()
            assert view.render_line(0).text.startswith(" Title ")
            assert view.render_line(1).text.startswith(" Song 11 ")
    async def test_the_cursor_row_has_the_cursor_style_and_no_other_row_does(self, make_harness_app, fake_db):
        songs = [make_song(i, title=f"Song {i}") for i in range(1, 4)]
        app = song_list(fake_db, songs, make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            view = app.query_one(SongsView)
            view.focus()
            view.move_cursor(row=1)
            await pilot.pause()
            cursor = view.get_component_rich_style("datatable--cursor").bgcolor
            backgrounds = [{segment.style.bgcolor for segment in view.render_line(y)} for y in (1, 2, 3)]
            assert [cursor in found for found in backgrounds] == [False, True, False]
    async def test_an_updated_song_shows_its_new_count(self, make_harness_app, fake_db):
        import dataclasses
        song = make_song(1, plays=1)
        app = song_list(fake_db, [song], make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.pause()
            view = app.query_one(SongsView)
            assert cells(view.render_line(1).text, TITLE, ARTIST, ALBUM, YEAR, PLAYS)[4] == " 1     "  # drawn before the update
            view.update_song(dataclasses.replace(song, plays=5))
            assert view.get_cell("1", "Plays") == 5
            assert cells(view.render_line(1).text, TITLE, ARTIST, ALBUM, YEAR, PLAYS)[4] == " 5     "
    async def test_an_empty_list_shows_the_header_and_selecting_does_nothing(self, make_harness_app, fake_db, fake_ap):
        app = song_list(fake_db, [], make_harness_app, ap=fake_ap)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.pause()
            view = app.query_one(SongsView)
            assert (view.row_count, view.cursor_row, view.virtual_size.height) == (0, 0, 1)
            assert view.render_line(0).text.startswith(" Title ")
            view.action_select_cursor()
            view.action_menu()
            await pilot.pause()
            assert not fake_ap.play.called


class TestSongListKeys:
    # what DataTable did with a row cursor, as measured on it before it was replaced
    async def test_arrows_pages_and_ends_move_the_cursor_and_scroll(self, make_harness_app, fake_db):
        songs = [make_song(i, title=f"Song {i:02}") for i in range(1, 51)]
        app = song_list(fake_db, songs, make_harness_app)
        async with app.run_test(size=(80, 20)) as pilot:
            view = app.query_one(SongsView)
            view.focus()
            await pilot.pause()
            page = view.scrollable_content_region.height - 1  # rows below the header
            await pilot.press("down", "down")
            assert view.cursor_row == 2
            await pilot.press("pagedown")
            assert view.cursor_row == 2 + page
            assert view.scroll_y <= view.cursor_row + 1 < view.scroll_y + view.scrollable_content_region.height
            await pilot.press("pageup")
            assert view.cursor_row == 2
            await pilot.press("ctrl+end")
            await pilot.pause()
            assert view.cursor_row == 49
            assert view.scroll_y == view.max_scroll_y  # the last row is in view
            await pilot.press("up")
            assert view.cursor_row == 48
            await pilot.press("ctrl+home")
            await pilot.pause()
            assert (view.cursor_row, view.scroll_y) == (0, 0)
            await pilot.press("up")
            assert view.cursor_row == 0
            await pilot.press("right", "right")
            await pilot.pause()
            assert view.scroll_x == 2
            await pilot.press("left")
            await pilot.pause()
            assert view.scroll_x == 1
            await pilot.press("end")
            await pilot.pause()
            assert view.scroll_x == view.max_scroll_x > 0
            await pilot.press("home")
            await pilot.pause()
            assert view.scroll_x == 0
            assert view.cursor_row == 0  # home and end scroll sideways only
    async def test_move_cursor_stays_within_the_rows(self, make_harness_app, fake_db):
        app = song_list(fake_db, [make_song(i, title=f"Song {i}") for i in range(1, 4)], make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.pause()
            view = app.query_one(SongsView)
            view.move_cursor(row=-1)
            assert view.cursor_row == 0
            view.move_cursor(row=10)
            assert view.cursor_row == 2


class TestSongListMouse:
    async def test_the_first_click_moves_the_cursor_and_a_second_click_plays(self, make_harness_app, fake_db, fake_ap, fake_rp):
        songs = [make_song(i, title=f"Song {i}", filepath=f"/music/{i}.mp3") for i in range(1, 6)]
        fake_db.get_all_songs.return_value = songs
        fake_db.get_song.side_effect = lambda song_id: songs[int(song_id) - 1]
        with patch("app.ui.pages.songs.LRC.get_lyrics", return_value=""):
            app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
            async with app.run_test(size=(160, 30)) as pilot:
                view = app.query_one(SongsView)
                await pilot.pause()
                await pilot.click(view, offset=(5, 3))  # the header, then rows 0, 1, 2
                await pilot.pause()
                assert view.cursor_row == 2
                assert not fake_ap.play.called
                await pilot.click(view, offset=(5, 3))
                await pilot.pause()
                fake_ap.play.assert_called_once_with("/music/3.mp3", 0.0, False)
                await pilot.click(view, offset=(5, 0))  # the header
                await pilot.pause()
                assert view.cursor_row == 2
                assert fake_ap.play.call_count == 1
    async def test_a_song_removed_since_the_list_was_drawn_says_so_instead_of_playing(self, make_harness_app, fake_db, fake_ap, fake_rp):
        # an Update removes songs in a thread, and the list catches up only when its refresh arrives
        fake_db.get_all_songs.return_value = [make_song(i, title=f"Song {i}") for i in range(1, 4)]
        fake_db.get_song.return_value = None  # gone from the library
        app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
        async with app.run_test(size=(160, 30)) as pilot:
            view = app.query_one(SongsView)
            view.focus()
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert not fake_ap.play.called
            assert [n.message for n in app._notifications] == ["This song is no longer in the library."]
    async def test_the_properties_of_a_removed_song_say_so_instead_of_opening(self, make_harness_app, fake_db):
        from app.ui.modals import PropertiesModal
        fake_db.get_all_songs.return_value = [make_song(1)]
        fake_db.get_song.return_value = None
        app = make_harness_app(SongsPage(), db=fake_db)
        async with app.run_test(size=(160, 30)) as pilot:
            view = app.query_one(SongsView)
            view.focus()
            await pilot.pause()
            await pilot.press("m")
            await pilot.pause()
            await pilot.press("enter")  # Properties, the first option
            await pilot.pause()
            assert not any(isinstance(screen, PropertiesModal) for screen in app.screen_stack)
            assert [n.message for n in app._notifications] == ["This song is no longer in the library."]
    async def test_hovering_highlights_a_row_until_a_key_moves_the_cursor(self, make_harness_app, fake_db):
        app = song_list(fake_db, [make_song(i, title=f"Song {i}") for i in range(1, 6)], make_harness_app)
        async with app.run_test(size=(160, 30)) as pilot:
            view = app.query_one(SongsView)
            view.focus()
            await pilot.pause()
            hover = view.get_component_rich_style("datatable--hover").bgcolor
            assert hover not in {segment.style.bgcolor for segment in view.render_line(3)}
            await pilot.hover(view, offset=(5, 3))
            await pilot.pause()
            assert hover in {segment.style.bgcolor for segment in view.render_line(3)}
            await pilot.press("down")
            await pilot.pause()
            assert hover not in {segment.style.bgcolor for segment in view.render_line(3)}
    async def test_a_new_listing_moves_the_hover_under_the_cursor(self, make_harness_app, fake_db):
        # as DataTable's clear() did, until the mouse moves again: the cursor's style covers it, so no row shows it
        app = song_list(fake_db, [make_song(i, title=f"Song {i}") for i in range(1, 6)], make_harness_app)
        async with app.run_test(size=(160, 30)) as pilot:
            view = app.query_one(SongsView)
            await pilot.pause()
            await pilot.hover(view, offset=(5, 3))
            await pilot.pause()
            view.set_rows(list(view.songs))
            await pilot.pause()
            hover = view.get_component_rich_style("datatable--hover").bgcolor
            assert [hover in {segment.style.bgcolor for segment in view.render_line(y)} for y in (1, 2, 3)] == [False, False, False]


class TestSongListWork:
    # the point of the list: what it does for 10,000 songs depends on the rows on screen
    async def test_scrolling_a_line_draws_only_the_row_that_came_into_view(self, make_harness_app, fake_db):
        # drawing every row on screen again took about 18 ms a frame with a 1,440-song library, at 150x30
        app = song_list(fake_db, [make_song(i, title=f"Song {i:03}") for i in range(1, 101)], make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            view = app.query_one(SongsView)
            await pilot.pause()
            with patch.object(view, "_values", wraps=view._values) as drawn:
                view.scroll_to(y=1, animate=False)
                await pilot.pause()
                assert [song.title for song, in (call.args for call in drawn.call_args_list)] == [f"Song {view.size.height:03}"]  # below the header, rows 1 to height-1 were on screen
            assert view.render_line(1).text.startswith(" Song 002")
    async def test_a_theme_change_redraws_the_rows_in_its_colours(self, make_harness_app, fake_db):
        app = song_list(fake_db, [make_song(i) for i in range(1, 4)], make_harness_app)
        async with app.run_test(size=(160, 20)) as pilot:
            view = app.query_one(SongsView)
            view.focus()
            await pilot.pause()
            cursor = view.render_line(1)
            app.theme = "textual-light" if app.theme != "textual-light" else "nord"
            await pilot.pause()
            assert view.render_line(1).text == cursor.text
            assert {segment.style.bgcolor for segment in view.render_line(1)} == {view.get_component_rich_style("datatable--cursor").bgcolor} | {
                view.get_component_rich_style("datatable--fixed-cursor").bgcolor}
            assert {segment.style.bgcolor for segment in view.render_line(1)} != {segment.style.bgcolor for segment in cursor}
    async def test_a_search_highlights_only_the_rows_on_screen(self, make_harness_app, fake_db, monkeypatch):
        highlighted = []
        highlight = song_list_module.highlight
        monkeypatch.setattr(song_list_module, "highlight", lambda matcher, text: (highlighted.append(text), highlight(matcher, text))[1])
        app = song_list(fake_db, [make_song(i, title=f"Night {i:04}") for i in range(1, 1001)], make_harness_app)
        async with app.run_test(size=(160, 30)) as pilot:
            view = app.query_one(SongsView)
            await search(app, pilot, view, "Night")
            await pilot.pause()
            assert view.row_count == 1000
            assert 0 < len(highlighted) <= 3 * 30  # title, artist and album of the rows drawn
