import logging
from textual.app import App

from .textual.messages import *

__version__ = "v0.0.1"
logger = logging.getLogger(__name__)

class MessageOrchestrator:
    app: App

    def __init__(self, app: App):
        self.app = app
    async def orchestrate(self, message: AppMessage):
        logger.info(f"received message of type {message}")
        if isinstance(message, DatabaseUpdate):
            main = self.app.get_screen("main") # the installed MainScreen the user sees; app.query_one searched the default screen
            if not main.is_mounted: # first setup: MainScreen reads the library when it mounts
                return
            match message.target:
                case "songs" if message.song_id is not None:
                    song = self.app.db.get_song(message.song_id)
                    if song is not None: # removed since: the removal's own refresh drops its rows
                        for table in main.query("SongTable, SongList"): # album and playlist tables, songs list
                            table.update_song(song)
                case "songs":
                    main.query_one("#songs_view").songs = self.app.db.get_all_songs()
                case "albums":
                    main.query_one("#albums_grid").albums = self.app.db.get_all_albums()
                case "playlists":
                    main.query_one("#playlists_sidebar").playlists = self.app.db.get_all_playlists()
                    details = main.query_one("#playlists_details")
                    if details.playlist is not None: # show its new name, description and songs
                        details.update_playlist(self.app.db.get_playlist(details.playlist.id))
                case "all":
                    main.query_one("#songs_view").songs = self.app.db.get_all_songs()
                    main.query_one("#albums_grid").albums = self.app.db.get_all_albums()
                    main.query_one("#playlists_sidebar").playlists = self.app.db.get_all_playlists()
                    main.settle() # an import replaced most of what was frozen
        if isinstance(message, AppStart):
            self.app.pop_screen()
            if self.app.cf.first_start:
                from ..ui.first_setup import FirstSetupScreen  # here, so app.core never imports app.ui at load
                self.app.push_screen(FirstSetupScreen())  # a fresh one, not installed, so finishing removes it
            else:
                self.app.push_screen("main")
        if isinstance(message, AppExit):
            main = self.app.get_screen("main")
            if main.is_mounted: # not from first setup, which never showed it
                main.save_session()
            self.app.exit()
        if isinstance(message, AppRestart): # setup finished: replace the wizard with the app, built now so it loads the import
            self.app.cf.first_start = False
            self.app.switch_screen("main")
        if isinstance(message, AppReset): # confirmed in Settings: empty everything, then run setup now
            from ..ui.first_setup import FirstSetupScreen
            from ..ui.main import MainScreen
            self.app.get_screen("main").tracker.stop() # song ids restart after the purge, so a last tick must not count a play
            self.app.ap.stop()
            self.app.rp.stop() # forget the song, so turning presence on later can't show it
            self.app.library.reset()
            self.app.theme = self.app.cf.theme # the reset settings that apply live
            self.app.rp.set_enabled(self.app.cf.rich_presence)
            self.app.switch_screen(FirstSetupScreen()) # takes the old MainScreen off the stack,
            self.app.uninstall_screen("main") # so the switch removes it, with its stale Settings values and now-playing bar
            self.app.install_screen(MainScreen(), "main") # setup finishes into this one, which reads the new library and config