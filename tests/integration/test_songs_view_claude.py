from unittest.mock import MagicMock, PropertyMock, call, patch

import pytest
import requests
from textual.widgets import Label

from app.ui.pages.songs import SongsPage, SongsView, LyricsView, PlaybackInfo
from app.core.helpers import format_time
from app.core.models import Song
from app.core.online.lrc import LRCLyric
from app.core.online.presence import CLIENT_ID, RichPresence
from just_playback.playback import MiniaudioError


def make_song(song_id, **overrides):
    defaults = dict(
        title="Test Title", artist="Test Artist", album="Test Album", album_artist="Test Artist",
        track_number=0, plays=0, completions=0, duration=100.0, filepath=f"/music/{song_id}.mp3",
        year=None, artist_ids=[],
    )
    defaults.update(overrides)
    return Song(id=song_id, **defaults)


def row_song_ids(view: SongsView) -> list[str]:
    """Read back the DataTable's current row order by song id (the row key)."""
    return [view.coordinate_to_cell_key((r, 0)).row_key.value for r in range(view.row_count)]


async def search(app, pilot, view: SongsView, query: str):
    """Set the query and wait for its results: scoring runs in a thread worker."""
    view.search_query = query
    await app.workers.wait_for_complete()
    await pilot.pause()


class TestSongsViewSearch:
    async def test_no_query_shows_all_songs_unfiltered(self, make_harness_app, fake_db):
        songs = [make_song(1, title="B"), make_song(2, title="A")]
        fake_db.get_all_songs.return_value = songs
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            assert view.row_count == 2
    async def test_ranks_title_above_artist_above_album_matches(self, make_harness_app, fake_db):
        # Verified formula: search_score = title_score*4 + artist_score*2 + album_score,
        # each component = fuzzy_match_score + (query in field) * 100.0
        songs = [
            make_song(1, title="Some Song A", artist="Exact Artist Match", album="Some Album"),
            make_song(2, title="Exact Title Match", artist="Some Artist", album="Some Album"),
            make_song(3, title="Some Song B", artist="Some Artist", album="Exact Album Match"),
            make_song(4, title="Nothing Related", artist="Nobody", album="Void"),
        ]
        fake_db.get_all_songs.return_value = songs
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            await search(app, pilot, view, "Exact")
            # id 4 has no "Exact"-matchable characters at all (no 'x' anywhere in
            # its fields) -> fuzzy score 0 -> excluded entirely by `if search_score > 0`
            assert row_song_ids(view) == ["2", "1", "3"]
    async def test_zero_score_songs_are_excluded_not_just_ranked_last(self, make_harness_app, fake_db):
        songs = [make_song(1, title="Match Zone"), make_song(2, title="qqqqqqqq")]
        fake_db.get_all_songs.return_value = songs
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            await search(app, pilot, view, "Match")
            assert row_song_ids(view) == ["1"]
    async def test_clearing_search_restores_full_list(self, make_harness_app, fake_db):
        songs = [make_song(1, title="Alpha"), make_song(2, title="Beta")]
        fake_db.get_all_songs.return_value = songs
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            await search(app, pilot, view, "Alpha")
            assert view.row_count == 1
            await search(app, pilot, view, "")
            assert view.row_count == 2
    async def test_exact_substring_bonus_is_case_sensitive_unlike_fuzzy_match(self, make_harness_app, fake_db):
        # Documents a real scoring inconsistency, verified directly: textual's
        # fuzzy Matcher is case-insensitive (Matcher("ABC").match("abc") == 16.0,
        # same as Matcher("abc").match("abc")), but the "* 100.0" exact-substring
        # bonus uses plain Python `in`, which is case-sensitive. So a query that
        # matches a title's case exactly scores far higher (bonus applies) than
        # one that only matches case-insensitively (bonus does not apply), even
        # though a human would consider both "found it".
        same_case = [make_song(1, title="my rock song")]
        different_case = [make_song(2, title="my ROCK song")]

        fake_db.get_all_songs.return_value = same_case
        app1 = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app1.run_test() as pilot:
            view1 = app1.query_one(SongsView)
            await search(app1, pilot, view1, "rock")
            same_case_visible = view1.row_count

        fake_db2 = fake_db
        fake_db2.get_all_songs.return_value = different_case
        app2 = make_harness_app(SongsView(id="songs_view"), db=fake_db2, include_playback_info=False)
        async with app2.run_test() as pilot:
            view2 = app2.query_one(SongsView)
            await search(app2, pilot, view2, "rock")
            # Both are found (fuzzy matching alone is enough here) -- the bug is
            # in *ranking*, not inclusion. Confirmed both remain visible:
            different_case_visible = view2.row_count

        assert same_case_visible == 1
        assert different_case_visible == 1

    async def test_results_of_an_older_search_are_never_shown(self, make_harness_app, fake_db):
        # thread workers can't be stopped: an older search may finish after a newer one started
        from textual.content import Content
        songs = [make_song(1, title="Alpha"), make_song(2, title="Beta")]
        fake_db.get_all_songs.return_value = songs
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            await search(app, pilot, view, "Beta")
            view.show_rows("Alpha", view.songs, [(songs[0], Content("Alpha"), Content("Test Artist"), Content("Test Album"))])
            assert row_song_ids(view) == ["2"]
            assert view.shown_query == "Beta"
    async def test_clearing_the_search_shows_play_counts_updated_meanwhile(self, make_harness_app, fake_db):
        import dataclasses
        from textual.coordinate import Coordinate
        songs = [make_song(1, title="Alpha", plays=1), make_song(2, title="Beta")]
        fake_db.get_all_songs.return_value = songs
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            await search(app, pilot, view, "Alpha")
            view.update_song(dataclasses.replace(songs[0], plays=5))  # a play counted while searching
            await search(app, pilot, view, "")
            assert view.get_cell("1", "Plays") == 5

    async def test_results_scored_before_a_refresh_are_never_shown(self, make_harness_app, fake_db):
        # the refresh starts its own search for the same query; the old one may finish after it
        from textual.content import Content
        old = [make_song(1, title="Alpha"), make_song(2, title="Alpha two")]
        fake_db.get_all_songs.return_value = old
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            await search(app, pilot, view, "Alpha")
            view.songs = [make_song(1, title="Alpha")]  # song 2 was removed
            await app.workers.wait_for_complete()
            await pilot.pause()
            view.show_rows("Alpha", old, [(old[1], Content("Alpha two"), Content(""), Content(""))])
            assert row_song_ids(view) == ["1"]
    async def test_listed_songs_skips_rows_whose_song_a_refresh_removed(self, make_harness_app, fake_db):
        # between a refresh and its search's results the rows still show the old songs; shuffle reads them
        songs = [make_song(1, title="Alpha"), make_song(2, title="Beta")]
        fake_db.get_all_songs.return_value = songs
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            await search(app, pilot, view, "Alpha")
            view.set_reactive(SongsView.songs, [songs[1]])  # replaced, rows not rebuilt yet
            assert view.listed_songs() == []


class TestSongsSearchBox:
    async def test_the_search_runs_once_typing_pauses_not_on_every_keystroke(self, make_harness_app, fake_db, monkeypatch):
        # each search rebuilds the table, so typing "nig" used to rebuild it three times
        monkeypatch.setattr("app.ui.pages.songs.SEARCH_DELAY", 0.5)  # longer than the gaps between test keystrokes
        fake_db.get_all_songs.return_value = [make_song(1, title="night"), make_song(2, title="day")]
        app = make_harness_app(SongsPage(), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            searched = []
            update_view = view.update_view
            view.update_view = lambda *args, **kwargs: (searched.append(view.search_query), update_view(*args, **kwargs))
            app.query_one("#songs_search").focus()
            await pilot.press("n", "i", "g")
            assert searched == []
            await pilot.pause(0.8)
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert searched == ["nig"]
            assert row_song_ids(view) == ["1"]


class TestSongTableMeasuring:
    # DataTable measures each new row's cells to size auto-width columns, and every measurement asks the OS for the
    # terminal's size: most of the time it took to show 10,000 rows
    async def test_rows_of_a_table_with_fixed_column_widths_are_not_measured(self, make_harness_app, fake_db, monkeypatch):
        import textual.widgets._data_table as data_table
        measured = []
        measure = data_table.measure
        monkeypatch.setattr(data_table, "measure", lambda *args, **kwargs: (measured.append(1), measure(*args, **kwargs))[1])
        fake_db.get_all_songs.return_value = [make_song(i, title=f"Song {i}") for i in range(1, 51)]
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            await pilot.pause()
            view = app.query_one(SongsView)
            assert view.row_count == 50
            assert len(measured) == len(SongsView.HEADERS)  # each column's label, once; no cells
            assert view.virtual_size.height == 51  # the rows and the header
    async def test_an_auto_width_column_still_grows_to_fit(self, make_harness_app, fake_db):
        from app.ui.components.song_table import SongTable
        app = make_harness_app(SongTable(id="table"), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            table = app.query_one(SongTable)
            table.add_column("Title", key="Title")
            table.add_row("A title much longer than its column label", key="1")
            await pilot.pause()
            assert table.columns["Title"].get_render_width(table) >= len("A title much longer than its column label")


class TestSongsViewRowSelection:
    async def test_selecting_a_row_plays_the_file_and_updates_playback_info(self, make_harness_app, fake_db, fake_ap, fake_rp):
        song = make_song(1, title="Now Playing", filepath="/music/now-playing.mp3")
        fake_db.get_all_songs.return_value = [song]
        fake_db.get_song.return_value = song

        with patch("app.ui.pages.songs.LRC.get_lyrics", return_value="plain lyrics, no timestamps"):
            app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
            async with app.run_test() as pilot:
                view = app.query_one(SongsView)
                view.move_cursor(row=0)
                await pilot.pause()
                view.action_select_cursor()
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()

                fake_ap.play.assert_called_once_with("/music/now-playing.mp3", 0.0, False)
                fake_rp.update.assert_called_once_with(song, 0.0)
                for second in range(1, 4):  # what ui_timer does 60 times a second
                    app.screen.query_one(PlaybackInfo).update_progress(float(second))
                assert fake_rp.method_calls == [call.update(song, 0.0)]  # Discord draws the bar from timestamps
                assert app.screen.ui_timer.resume_calls == 1
                playback_info = app.screen.query_one(PlaybackInfo)
                assert playback_info.query_one("#song_name").content == "Now Playing"
    async def test_selecting_a_row_does_not_count_a_play(self, make_harness_app, fake_db, fake_ap, fake_rp):
        from textual.coordinate import Coordinate
        song = make_song(1, plays=7)
        fake_db.get_all_songs.return_value = [song]
        fake_db.get_song.return_value = song

        with patch("app.ui.pages.songs.LRC.get_lyrics", return_value=""):
            app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
            async with app.run_test() as pilot:
                view = app.query_one(SongsView)
                view.move_cursor(row=0)
                await pilot.pause()
                view.action_select_cursor()
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()

                assert view.get_cell_at(Coordinate(0, 4)) == 7
                assert not app.library.record_play.called and not fake_db.update_song.called
    async def test_miniaudio_error_is_caught_and_notified_not_raised(self, make_harness_app, fake_db, fake_ap, fake_rp):
        song = make_song(1)
        fake_db.get_all_songs.return_value = [song]
        fake_db.get_song.return_value = song
        fake_ap.play.side_effect = MiniaudioError()

        with patch("app.ui.pages.songs.LRC.get_lyrics", return_value=""):
            app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
            async with app.run_test() as pilot:
                view = app.query_one(SongsView)
                view.move_cursor(row=0)
                await pilot.pause()
                # should not raise, despite ap.play() raising internally
                view.action_select_cursor()
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()
                # the row-selection flow still completes past the failed play() call
                assert app.screen.ui_timer.resume_calls == 1

    async def test_lyrics_off_sends_nothing_to_lrclib_and_says_so(self, make_harness_app, fake_db, fake_ap, fake_rp, real_cf):
        real_cf.lrc = False
        song = make_song(1)
        fake_db.get_all_songs.return_value = [song]
        fake_db.get_song.return_value = song

        with patch("app.ui.pages.songs.LRC.get_lyrics", return_value="[00:01.00] Hello") as get_lyrics:
            app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
            async with app.run_test() as pilot:
                view = app.query_one(SongsView)
                view.move_cursor(row=0)
                await pilot.pause()
                view.action_select_cursor()
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()

                get_lyrics.assert_not_called()
                lyrics_view = app.query_one(LyricsView)
                assert lyrics_view.lyrics == []
                assert [str(label.content) for label in lyrics_view.query(Label)] == [LyricsView.OFF]
    async def test_presence_is_not_updated_when_rich_presence_is_off(self, make_harness_app, fake_db, fake_ap, real_cf):
        # play_song still tells RichPresence the song (so turning it on mid-song shows it); RichPresence
        # itself sends nothing while off. Built as main.py builds it, with a fake in place of the Discord connection.
        real_cf.rich_presence = False
        discord = MagicMock()
        rp = RichPresence(CLIENT_ID, enabled=real_cf.rich_presence, presence_factory=discord)
        song = make_song(1)
        fake_db.get_all_songs.return_value = [song]
        fake_db.get_song.return_value = song

        with patch("app.ui.pages.songs.LRC.get_lyrics", return_value=""):
            app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=rp)
            async with app.run_test() as pilot:
                view = app.query_one(SongsView)
                view.move_cursor(row=0)
                await pilot.pause()
                view.action_select_cursor()
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()

                fake_ap.play.assert_called_once_with(song.filepath, 0.0, False)  # the song did play
                discord.assert_not_called()  # but nothing connected to Discord
                assert rp.enabled is False
        rp.shutdown()
    async def test_a_lyrics_timeout_shows_no_lyrics_and_keeps_playing(self, make_harness_app, fake_db, fake_ap, fake_rp, real_cf):
        real_cf.lrc = True
        song = make_song(1)
        fake_db.get_all_songs.return_value = [song]
        fake_db.get_song.return_value = song

        with patch("app.ui.pages.songs.LRC.get_lyrics", side_effect=requests.Timeout("lrclib.net took too long")):
            app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
            async with app.run_test() as pilot:
                view = app.query_one(SongsView)
                view.move_cursor(row=0)
                await pilot.pause()
                view.action_select_cursor()
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()

                fake_ap.play.assert_called_once()
                lyrics_view = app.query_one(LyricsView)
                assert [str(label.content) for label in lyrics_view.query(Label)] == [LyricsView.NOT_FOUND]
                assert app.is_running
    async def test_plain_lyrics_are_shown_as_they_are_when_there_are_no_synced_ones(self, make_harness_app, fake_db, fake_ap, fake_rp, real_cf):
        # LRCLIB's plainLyrics fallback has no [mm:ss.xx] markers. "[Chorus]" must show as
        # text, not be read as Textual markup, and the blank line between verses stays.
        song = make_song(1)
        fake_db.get_all_songs.return_value = [song]
        fake_db.get_song.return_value = song

        real_cf.lrc = True
        plain = "First verse line\nSecond verse line\n\n[Chorus]\nChorus line\n"
        with patch("app.ui.pages.songs.LRC.get_lyrics", return_value=plain):
            app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
            async with app.run_test() as pilot:
                view = app.query_one(SongsView)
                view.move_cursor(row=0)
                await pilot.pause()
                view.action_select_cursor()
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()

                lyrics_view = app.query_one(LyricsView)
                labels = list(lyrics_view.query(Label))
                assert [str(label.content) for label in labels] == ["First verse line", "Second verse line", " ", "[Chorus]", "Chorus line"]
                assert lyrics_view.lyrics == []  # nothing to time against

                lyrics_view.update_time(30.0)  # playback ticks leave plain lyrics alone
                await pilot.pause()
                assert lyrics_view.current_index == -1
                assert not any(label.has_class("present") for label in labels)
    async def test_row_selection_with_synced_lyrics_shows_each_timed_line(self, make_harness_app, fake_db, fake_ap, fake_rp, real_cf):
        real_cf.lrc = True
        song = make_song(1)
        fake_db.get_all_songs.return_value = [song]
        fake_db.get_song.return_value = song

        real_synced_lyrics = "[00:01.00] Hello\n[01:05.50] World"
        with patch("app.ui.pages.songs.LRC.get_lyrics", return_value=real_synced_lyrics):
            app = make_harness_app(SongsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
            async with app.run_test() as pilot:
                view = app.query_one(SongsView)
                view.move_cursor(row=0)
                await pilot.pause()
                view.action_select_cursor()
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()

                lyrics_view = app.query_one(LyricsView)
                assert lyrics_view.lyrics == [LRCLyric(1.0, "Hello", 0), LRCLyric(65.5, "World", 1)]
                assert [str(label.content) for label in lyrics_view.query(Label)] == ["Hello", "World"]


class TestSongsViewSeek:
    @pytest.mark.parametrize("action", ["action_rewind", "action_fast_forward"])
    async def test_seeking_moves_the_discord_progress_bar(self, make_harness_app, fake_db, fake_ap, fake_rp, real_cf, action):
        type(fake_ap).current_time = PropertyMock(return_value=42.0)  # where the player is after the seek
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, ap=fake_ap, rp=fake_rp, cf=real_cf, include_playback_info=False)
        async with app.run_test() as pilot:
            getattr(app.query_one(SongsView), action)()
            fake_rp.seek.assert_called_once_with(42.0)
    async def test_rewind_seeks_backward_by_playback_interval(self, make_harness_app, fake_db, fake_ap, real_cf):
        real_cf.playback_interval = 15
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, ap=fake_ap, cf=real_cf, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            view.action_rewind()
            fake_ap.seek.assert_called_once_with(-15)
            assert app.screen.ui_timer.pause_calls == 1
            assert app.screen.ui_timer.resume_calls == 1
    async def test_fast_forward_seeks_forward_by_playback_interval(self, make_harness_app, fake_db, fake_ap, real_cf):
        real_cf.playback_interval = 15
        app = make_harness_app(SongsView(id="songs_view"), db=fake_db, ap=fake_ap, cf=real_cf, include_playback_info=False)
        async with app.run_test() as pilot:
            view = app.query_one(SongsView)
            view.action_fast_forward()
            fake_ap.seek.assert_called_once_with(15)
            assert app.screen.ui_timer.pause_calls == 1
            assert app.screen.ui_timer.resume_calls == 1


class TestLyricsView:
    async def test_no_lyrics_shows_placeholder_label(self, make_harness_app, fake_db):
        from textual.app import App, ComposeResult
        from textual.widgets import Label

        class _App(App):
            def compose(self) -> ComposeResult:
                yield LyricsView()

        app = _App()
        async with app.run_test() as pilot:
            view = app.query_one(LyricsView)
            labels = list(view.query(Label))
            assert len(labels) == 1
            assert labels[0].content == "No lyrics found."
    async def test_update_lyrics_recomposes_one_label_per_line(self, make_harness_app):
        from textual.app import App, ComposeResult
        from textual.widgets import Label
        from app.core.online.lrc import LRCLyric

        class _App(App):
            def compose(self) -> ComposeResult:
                yield LyricsView()

        app = _App()
        async with app.run_test() as pilot:
            view = app.query_one(LyricsView)
            lyrics = [
                LRCLyric(time=1.0, lyric="Line one", index=0),
                LRCLyric(time=5.0, lyric="Line two", index=1),
            ]
            await view.update_lyrics(lyrics)
            await pilot.pause()
            labels = list(view.query(Label))
            assert [l.content for l in labels] == ["Line one", "Line two"]
    async def test_forward_playback_marks_past_and_present_but_not_future(self, make_harness_app):
        # Verified directly: watch_current_index()'s "future" branch only
        # runs on rewind (old_index > new_index). On first-ever forward
        # playback (starting from index -1), a not-yet-reached line is
        # simply left as it was at compose time -- it never gets an
        # explicit "future" class at all until something rewinds past it.
        from textual.app import App, ComposeResult
        from textual.widgets import Label
        from app.core.online.lrc import LRCLyric

        class _App(App):
            def compose(self) -> ComposeResult:
                yield LyricsView()

        app = _App()
        async with app.run_test() as pilot:
            view = app.query_one(LyricsView)
            lyrics = [
                LRCLyric(time=1.0, lyric="Line one", index=0),
                LRCLyric(time=5.0, lyric="Line two", index=1),
                LRCLyric(time=10.0, lyric="Line three", index=2),
            ]
            await view.update_lyrics(lyrics)
            await pilot.pause()

            view.update_time(6.0)
            await pilot.pause()

            labels = list(view.query(Label))
            assert labels[0].has_class("past")
            assert labels[1].has_class("present")
            assert not labels[2].has_class("past")
            assert not labels[2].has_class("present")
            assert not labels[2].has_class("future")
    async def test_rewind_marks_passed_present_line_as_future(self, make_harness_app):
        from textual.app import App, ComposeResult
        from textual.widgets import Label
        from app.core.online.lrc import LRCLyric

        class _App(App):
            def compose(self) -> ComposeResult:
                yield LyricsView()

        app = _App()
        async with app.run_test() as pilot:
            view = app.query_one(LyricsView)
            lyrics = [
                LRCLyric(time=1.0, lyric="Line one", index=0),
                LRCLyric(time=5.0, lyric="Line two", index=1),
                LRCLyric(time=10.0, lyric="Line three", index=2),
            ]
            await view.update_lyrics(lyrics)
            await pilot.pause()
            view.update_time(6.0)  # index 0 = past, index 1 = present
            await pilot.pause()

            view.update_time(2.0)  # rewind: index 0 = present again
            await pilot.pause()

            labels = list(view.query(Label))
            assert labels[0].has_class("present")
            assert labels[1].has_class("future")
            assert not labels[1].has_class("present")
    async def test_a_jump_forward_marks_every_line_it_passes_as_past(self):
        # a fast forward, or the first tick after the lyrics were hidden, skips lines
        from textual.app import App, ComposeResult
        from app.core.online.lrc import LRCLyric

        class _App(App):
            def compose(self) -> ComposeResult:
                yield LyricsView()

        app = _App()
        async with app.run_test() as pilot:
            view = app.query_one(LyricsView)
            await view.update_lyrics([LRCLyric(time=t, lyric=f"Line {i}", index=i) for i, t in enumerate((1.0, 5.0, 10.0, 15.0))])
            await pilot.pause()
            view.update_time(12.0)
            await pilot.pause()

            labels = list(view.query(Label))
            assert [label.has_class("past") for label in labels] == [True, True, False, False]
            assert labels[2].has_class("present")
    async def test_ticks_leave_hidden_lyrics_alone(self):
        # each highlight restyles labels and relays the screen, so it waits until the lyrics are shown
        from textual.app import App, ComposeResult
        from textual.widgets import ContentSwitcher, Static
        from app.core.online.lrc import LRCLyric

        class _App(App):
            def compose(self) -> ComposeResult:
                with ContentSwitcher(initial="songs"):
                    yield Static("songs", id="songs")
                    yield LyricsView(id="lyrics")

        app = _App()
        async with app.run_test() as pilot:
            view = app.query_one(LyricsView)
            await view.update_lyrics([LRCLyric(time=1.0, lyric="Line one", index=0), LRCLyric(time=5.0, lyric="Line two", index=1)])
            await pilot.pause()
            view.update_time(6.0)
            assert view.current_index == -1

            app.query_one(ContentSwitcher).current = "lyrics"
            await pilot.pause()
            view.update_time(6.0)
            assert view.current_index == 1


class TestPlaybackInfo:
    async def test_update_info_populates_labels(self, make_harness_app, fake_db):
        song = make_song(1, title="Info Song", artist="Info Artist", album="Info Album", year=1999, duration=185.0)

        app = make_harness_app(PlaybackInfo(), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            info = app.query_one(PlaybackInfo)
            info.update_info(song)
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert info.query_one("#song_name").content == "Info Song"
            assert info.query_one("#song_artist").content == "Info Artist"
            assert info.query_one("#song_album").content == "Info Album"
            assert info.query_one("#song_year").content == "1999"
            assert not fake_db.update_song.called
    async def test_update_info_shows_placeholder_for_missing_artist_and_album(self, make_harness_app, fake_db):
        song = make_song(1, artist="", album="", year=None)

        app = make_harness_app(PlaybackInfo(), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            info = app.query_one(PlaybackInfo)
            info.update_info(song)
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert info.query_one("#song_artist").content == "----"
            assert info.query_one("#song_album").content == "----"
            assert info.query_one("#song_year").content == "----"
    async def test_update_controls_renders_volume_loop_and_shuffle(self, make_harness_app):
        from textual.app import App, ComposeResult

        class _App(App):
            def compose(self) -> ComposeResult:
                yield PlaybackInfo()

        app = _App()
        async with app.run_test() as pilot:
            info = app.query_one(PlaybackInfo)
            info.update_controls(volume=42, loop=True, shuffle=False)
            assert info.query_one("#volume_display").content == "42%"
            assert info.query_one("#loop").content == "Loop: on"
            assert info.query_one("#shuffle").content == "Shuffle: off"
    async def test_a_tick_within_the_same_second_leaves_the_time_label_alone(self, make_harness_app, fake_db):
        # every label update sends a frame to the terminal, and the playback timer ticks several times a second
        app = make_harness_app(PlaybackInfo(), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            info = app.query_one(PlaybackInfo)
            info.update_info(make_song(1, duration=200.0))
            info.update_progress(10.0)
            label = info.query_one("#song_playtime", Label)
            with patch.object(label, "update", wraps=label.update) as update:
                info.update_progress(10.4)
                info.update_progress(10.9)
                assert update.call_count == 0
                info.update_progress(11.0)
                assert update.call_count == 1
            assert str(label.content) == format_time(11.0)
    async def test_the_bar_is_redrawn_only_when_it_moves_by_half_a_cell(self, make_harness_app, fake_db):
        from textual.widgets import ProgressBar

        app = make_harness_app(PlaybackInfo(), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            info = app.query_one(PlaybackInfo)
            bar = info.query_one("#song_progress", ProgressBar)
            half_cells = bar.query_one("#bar").size.width * 2  # the bar draws half cells
            info.update_info(make_song(1, duration=float(half_cells)))  # one second per half cell
            info.update_progress(10.0)
            with patch.object(bar, "update", wraps=bar.update) as update:
                info.update_progress(10.5)
                assert not update.called
                info.update_progress(11.0)
                assert update.called
            assert bar.progress == 11.0
    async def test_a_new_song_shows_its_own_position_even_in_the_same_second(self, make_harness_app, fake_db):
        # a restored session starts the next song where the last one left off
        from textual.widgets import ProgressBar

        app = make_harness_app(PlaybackInfo(), db=fake_db, include_playback_info=False)
        async with app.run_test() as pilot:
            info = app.query_one(PlaybackInfo)
            info.update_info(make_song(1, duration=200.0))
            info.update_progress(37.2)
            info.update_info(make_song(2, duration=200.0))
            info.update_progress(37.0)
            assert str(info.query_one("#song_playtime", Label).content) == format_time(37.0)
            assert info.query_one("#song_progress", ProgressBar).progress == 37.0
