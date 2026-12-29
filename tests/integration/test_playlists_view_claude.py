from time import time

from textual.coordinate import Coordinate
from textual.widgets import OptionList, DataTable, Button, Input

from app.ui.pages.playlists import PlaylistsPage, PlaylistsSidebar, PlaylistsDetails
from app.core.database import DuplicatePlaylistError
from app.ui.modals import PlaylistCreateModal, PlaylistEditModal
from app.core.models import Playlist, Song
from just_playback.playback import MiniaudioError


def make_playlist(playlist_id=1, **overrides):
    defaults = dict(name="My Playlist", description="A description", created=time(), tracks=0, duration=0.0)
    defaults.update(overrides)
    return Playlist(id=playlist_id, **defaults)


def make_song(song_id, **overrides):
    defaults = dict(
        title="Test Title", artist="Test Artist", album="Test Album", album_artist="Test Artist",
        track_number=1, plays=0, completions=0, duration=100.0, filepath=f"/music/{song_id}.mp3",
        year=None, artist_ids=[],
    )
    defaults.update(overrides)
    return Song(id=song_id, **defaults)


class TestPlaylistsSidebar:
    async def test_populates_option_list_from_db_on_mount(self, make_harness_app, fake_db):
        playlists = [make_playlist(1, name="Alpha"), make_playlist(2, name="Beta")]
        fake_db.get_all_playlists.return_value = playlists
        app = make_harness_app(PlaylistsPage(), db=fake_db)
        async with app.run_test() as pilot:
            option_list = app.query_one(PlaylistsSidebar).query_one(OptionList)
            assert option_list.option_count == 2
            assert option_list.get_option_at_index(0).prompt == "Alpha"
            assert option_list.get_option_at_index(1).prompt == "Beta"
    async def test_selecting_an_option_populates_details(self, make_harness_app, fake_db):
        playlist = make_playlist(1, name="Selected Playlist")
        fake_db.get_all_playlists.return_value = [playlist]
        fake_db.get_playlist.return_value = playlist
        app = make_harness_app(PlaylistsPage(), db=fake_db)
        async with app.run_test() as pilot:
            option_list = app.query_one(PlaylistsSidebar).query_one(OptionList)
            option_list.highlighted = 0
            await pilot.pause()
            option_list.action_select()
            await pilot.pause()
            details = app.query_one(PlaylistsDetails)
            assert details.query_one("#playlist_name").content == "Selected Playlist"
    async def test_create_button_pushes_create_modal(self, make_harness_app, fake_db):
        fake_db.get_all_playlists.return_value = []
        app = make_harness_app(PlaylistsPage(), db=fake_db)
        async with app.run_test() as pilot:
            create_button = app.query_one(PlaylistsSidebar).query_one(Button)
            await pilot.click(create_button)
            await pilot.pause()
            assert isinstance(app.screen, PlaylistCreateModal)


class TestPlaylistsDetails:
    async def test_update_playlist_renders_all_fields_and_enables_buttons(self, make_harness_app, fake_db):
        playlist = make_playlist(1, name="Road Trip", description="Songs for driving", tracks=5, duration=1234.0)
        fake_db.get_all_playlists.return_value = [playlist]
        fake_db.get_songs_from_playlist.return_value = []
        app = make_harness_app(PlaylistsPage(), db=fake_db)
        async with app.run_test() as pilot:
            details = app.query_one(PlaylistsDetails)
            details.update_playlist(playlist)
            await pilot.pause()

            assert details.query_one("#playlist_name").content == "Road Trip"
            assert details.query_one("#playlist_description").content == "Songs for driving"
            assert details.query_one("#playlist_tracks").content == "5 songs"
            assert details.query_one("#edit_button", Button).disabled is False
            assert details.query_one("#delete_button", Button).disabled is False
    async def test_songs_are_listed_in_insertion_order_with_1_based_labels(self, make_harness_app, fake_db):
        playlist = make_playlist(1)
        songs = [make_song(1, title="First"), make_song(2, title="Second"), make_song(3, title="Third")]
        fake_db.get_all_playlists.return_value = [playlist]
        fake_db.get_songs_from_playlist.return_value = songs
        app = make_harness_app(PlaylistsPage(), db=fake_db)
        async with app.run_test() as pilot:
            details = app.query_one(PlaylistsDetails)
            details.update_playlist(playlist)
            await pilot.pause()

            table = details.query_one("#playlist_songs", DataTable)
            titles = [table.get_cell_at(Coordinate(r, 0)) for r in range(table.row_count)]
            assert titles == ["First", "Second", "Third"]
    async def test_selecting_a_song_row_plays_it_and_updates_playback_info(self, make_harness_app, fake_db, fake_ap, fake_rp):
        from app.ui.pages.songs import PlaybackInfo

        playlist = make_playlist(1)
        song = make_song(1, title="Playlist Track", plays=4, filepath="/music/pt.mp3")
        fake_db.get_all_playlists.return_value = [playlist]
        fake_db.get_songs_from_playlist.return_value = [song]
        fake_db.get_song.return_value = song

        app = make_harness_app(PlaylistsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
        async with app.run_test() as pilot:
            details = app.query_one(PlaylistsDetails)
            details.update_playlist(playlist)
            await pilot.pause()

            table = details.query_one("#playlist_songs", DataTable)
            table.move_cursor(row=0)
            await pilot.pause()
            table.action_select_cursor()
            await pilot.pause()

            fake_ap.play.assert_called_once_with("/music/pt.mp3", 0.0, False)
            fake_rp.update.assert_called_once_with(song, 0.0)
            assert app.screen.ui_timer.resume_calls == 1
            assert table.get_cell_at(Coordinate(0, 1)) == 4  # selecting doesn't count a play
            info = app.screen.query_one(PlaybackInfo)
            assert info.query_one("#song_name").content == "Playlist Track"
    async def test_miniaudio_error_is_caught_not_raised(self, make_harness_app, fake_db, fake_ap, fake_rp):
        playlist = make_playlist(1)
        song = make_song(1)
        fake_db.get_all_playlists.return_value = [playlist]
        fake_db.get_songs_from_playlist.return_value = [song]
        fake_db.get_song.return_value = song
        fake_ap.play.side_effect = MiniaudioError()

        app = make_harness_app(PlaylistsPage(), db=fake_db, ap=fake_ap, rp=fake_rp)
        async with app.run_test() as pilot:
            details = app.query_one(PlaylistsDetails)
            details.update_playlist(playlist)
            await pilot.pause()
            table = details.query_one("#playlist_songs", DataTable)
            table.move_cursor(row=0)
            await pilot.pause()
            table.action_select_cursor()  # should not raise
            await pilot.pause()
            assert app.screen.ui_timer.resume_calls == 1
    async def test_edit_button_pushes_edit_modal(self, make_harness_app, fake_db):
        playlist = make_playlist(1)
        fake_db.get_all_playlists.return_value = [playlist]
        fake_db.get_songs_from_playlist.return_value = []
        app = make_harness_app(PlaylistsPage(), db=fake_db)
        async with app.run_test() as pilot:
            details = app.query_one(PlaylistsDetails)
            details.update_playlist(playlist)
            await pilot.pause()
            await pilot.click("#edit_button")
            await pilot.pause()
            assert isinstance(app.screen, PlaylistEditModal)
    async def test_delete_button_has_no_handler(self, make_harness_app, fake_db):
        # Real finding: update_playlist() explicitly enables #delete_button
        # (disabled = False) once a playlist is selected, but there is no
        # @on(Button.Pressed, "#delete_button") handler anywhere in
        # PlaylistsDetails -- only #edit_button has one. The button
        # visibly invites a click that silently does nothing: no screen
        # change, no db call, no exception. Confirmed directly below by
        # clicking it and asserting nothing happened, rather than
        # asserting an absence of a handler by inspection.
        playlist = make_playlist(1)
        fake_db.get_all_playlists.return_value = [playlist]
        fake_db.get_songs_from_playlist.return_value = []
        app = make_harness_app(PlaylistsPage(), db=fake_db)
        async with app.run_test() as pilot:
            details = app.query_one(PlaylistsDetails)
            details.update_playlist(playlist)
            await pilot.pause()
            assert details.query_one("#delete_button", Button).disabled is False

            screen_before = app.screen
            await pilot.click("#delete_button")
            await pilot.pause()

            assert app.screen is screen_before  # no screen was pushed
            assert not isinstance(app.screen, (PlaylistCreateModal, PlaylistEditModal))
            fake_db.delete_song.assert_not_called()
            app.library.edit_playlist.assert_not_called()


class TestPlaylistModalsDuplicateName:
    async def test_create_stays_open_and_shows_the_error(self, make_harness_app, fake_library):
        fake_library.create_playlist.side_effect = DuplicatePlaylistError("taken")
        app = make_harness_app(PlaylistsPage())
        async with app.run_test() as pilot:
            await app.push_screen(PlaylistCreateModal())
            app.screen.query_one("#playlist_name", Input).value = "Dup"
            await pilot.pause()
            app.screen.query_one("#create_button", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, PlaylistCreateModal)
            assert [(n.message, n.severity) for n in app._notifications] == [("taken", "error")]
    async def test_edit_stays_open_then_saves_both_fields(self, make_harness_app, fake_library):
        fake_library.edit_playlist.side_effect = [DuplicatePlaylistError("taken"), None]
        app = make_harness_app(PlaylistsPage())
        async with app.run_test() as pilot:
            await app.push_screen(PlaylistEditModal(make_playlist(1)))
            app.screen.query_one("#playlist_name", Input).value = "New"
            app.screen.query_one("#playlist_description", Input).value = "desc"
            await pilot.pause()
            app.screen.query_one("#edit_button", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, PlaylistEditModal)
            await pilot.pause(0.3)  # Button ignores presses during its 0.2 s "-active" effect
            app.screen.query_one("#edit_button", Button).press()
            await pilot.pause()
            assert not isinstance(app.screen, PlaylistEditModal)
            fake_library.edit_playlist.assert_called_with(1, "New", "desc")
            assert [n.message for n in app._notifications][-1] == 'Saved playlist "New"'
