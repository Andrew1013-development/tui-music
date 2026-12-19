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
            match message.target:
                case "songs":
                    self.app.query_one("#songs_view").songs = self.app.db.get_all_songs()
                case "albums":
                    self.app.query_one("#albums_grid").albums = self.app.db.get_all_albums()
                case "playlists":
                    self.app.query_one("#playlists_sidebar").playlists = self.app.db.get_all_playlists()
                case "all":
                    self.app.query_one("#songs_view").songs = self.app.db.get_all_songs()
                    self.app.query_one("#albums_grid").albums = self.app.db.get_all_albums()
                    self.app.query_one("#playlists_sidebar").playlists = self.app.db.get_all_playlists()
        if isinstance(message, AppStart):
            self.app.pop_screen()
            if self.app.cf.first_start:
                self.app.push_screen("first-setup")
            else:
                self.app.push_screen("main")
        if isinstance(message, AppExit):
            self.app.exit()
        if isinstance(message, AppRestart):
            if self.app.cf.first_start:
                self.app.cf.first_start = False
            await self.app.action_quit()
        if isinstance(message, AppRestart):
            pass
        if isinstance(message, AppReset):
            self.app.cf.reset_config()
            self.app.db.purge_library(lambda: None)