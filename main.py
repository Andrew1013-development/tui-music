import logging
import sys
import time

from textual import on
from textual.app import App
from textual.logging import TextualHandler

from app.ui.main import MainScreen
from app.ui.loading import LoadingScreen
from app.ui.exiting import ExitingScreen

from app.core.database import Database, UnsupportedDatabaseError
from app.core.audio import AudioPlayback
from app.core.config import Configuration
from app.core.online.presence import CLIENT_ID, RichPresence
from app.core.misc import suy
from app.core.helpers import apply_log_level
from app.core.textual.messages import AppMessage
from app.core.orchestrator import MessageOrchestrator
from app.core.controller import LibraryController

logging.basicConfig(
    level=logging.INFO, # until TUIMusic reads cf.logging_level
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
    force=True,
    handlers=[
        logging.FileHandler("tuimusic.log"),
        TextualHandler()
    ],
)
logging.getLogger("urllib3").setLevel(logging.WARNING) # a connection and a response line per request, at DEBUG
for name in ("pylast", "httpx2", "httpcore2"): # pylast logs every answer at DEBUG, and one holds the last.fm session key
    logging.getLogger(name).setLevel(logging.WARNING)

class TUIMusic(App[None]):
    db: Database
    ap: AudioPlayback
    cf: Configuration
    rp: RichPresence
    mo: MessageOrchestrator
    library: LibraryController

    TITLE = "TUIMusic"
    SUB_TITLE = suy.get_string()
    CSS_PATH = [
        # pages
        "./app/ui/styles/pages/songs.tcss",
        "./app/ui/styles/pages/albums.tcss",
        "./app/ui/styles/pages/playlists.tcss",
        "./app/ui/styles/pages/folders.tcss",
        "./app/ui/styles/pages/settings.tcss",
        "./app/ui/styles/pages/welcome.tcss",
        "./app/ui/styles/pages/misc.tcss",
        # modals
        "./app/ui/styles/modals/quit_modal.tcss",
        "./app/ui/styles/modals/properties_modal.tcss",
        "./app/ui/styles/modals/playlist_modal.tcss",
        "./app/ui/styles/modals/context_menu.tcss",
        # components
        "./app/ui/styles/components/theme.tcss",
        "./app/ui/styles/components/file.tcss",
        "./app/ui/styles/components/options.tcss",
    ]
    SCREENS = {
        "main": MainScreen,
        "loading": LoadingScreen,
        "exiting": ExitingScreen,
    }

    def __init__(self):
        super().__init__()
        try:
            self.db = Database()
        except UnsupportedDatabaseError as e:
            sys.exit(str(e))
        self.ap = AudioPlayback()
        self.cf = Configuration()
        apply_log_level(self.cf.logging_level)
        self.rp = RichPresence(CLIENT_ID, enabled=self.cf.rich_presence) # connects to Discord only while the setting is on
        self.mo = MessageOrchestrator(self)
        self.library = LibraryController(self) # every library write goes through here
    # impose loading screen on top of app screen -> mask loading procedure
    def on_mount(self):
        if self.cf.theme in self.available_themes: # old configs may hold misspelled names, e.g. "cappuccin-mocha"
            self.theme = self.cf.theme
        self.push_screen("loading")
    # override the default quit action to force cleanup tasks
    async def action_quit(self):
        self.push_screen("exiting")
    @on(AppMessage)
    async def orchestrate_message(self, message: AppMessage):
        await self.mo.orchestrate(message)

if __name__ == "__main__":
    app = TUIMusic()
    app.run()
