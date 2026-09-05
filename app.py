import logging
import time

from textual import on
from textual.app import App
from textual.logging import TextualHandler
from textual.screen import Screen

from ui.main import MainScreen
from ui.loading import LoadingScreen
from ui.first_setup import FirstSetupScreen
from ui.exiting import ExitingScreen

from core.database import Database
from core.audio import AudioPlayback
from core.config import Configuration
from core.online.presence import RichPresence
from core.misc import suy
from core.textual.messages import AppMessage
from core.orchestrator import MessageOrchestrator

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
    force=True,
    handlers=[
        logging.FileHandler("tuimusic.log"),
        TextualHandler()
    ],
)

class TUIMusic(App[None]):
    db: Database
    ap: AudioPlayback
    cf: Configuration
    rp: RichPresence
    mo: MessageOrchestrator

    TITLE = "TUIMusic"
    SUB_TITLE = suy.get_string()
    CSS_PATH = [
        # pages
        "./ui/styles/pages/songs.tcss",
        "./ui/styles/pages/albums.tcss",
        "./ui/styles/pages/playlists.tcss",
        "./ui/styles/pages/folders.tcss",
        "./ui/styles/pages/settings.tcss",
        "./ui/styles/pages/welcome.tcss",
        "./ui/styles/pages/misc.tcss",
        # modals
        "./ui/styles/modals/quit_modal.tcss",
        "./ui/styles/modals/properties_modal.tcss",
        "./ui/styles/modals/playlist_modal.tcss",
        "./ui/styles/modals/context_menu.tcss",
        # components
        "./ui/styles/components/theme.tcss",
        "./ui/styles/components/file.tcss",
    ]
    SCREENS = {
        "main": MainScreen,
        "loading": LoadingScreen,
        "exiting": ExitingScreen,
        "first-setup": FirstSetupScreen,
    }

    def __init__(self):
        super().__init__()
        self.db = Database()
        self.ap = AudioPlayback()
        self.cf = Configuration()
        self.rp = RichPresence("1450803210024648826")
        self.mo = MessageOrchestrator(self)
    # override the default screen getter to use custom default screen
    def get_default_screen(self) -> Screen:
        return MainScreen()
    # impose loading screen on top of app screen -> mask loading procedure
    def on_mount(self):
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
