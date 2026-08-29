from just_playback import Playback
import logging
import os

__version__ = "v0.0.1"
logger = logging.getLogger(__name__)

class SetupAudioPlayback:
    _bgm: Playback
    _sfx: Playback

    # asset paths
    BGM_TRACK = "./assets/setup/bgm.mp3"
    SFX_TIP_IN = "./assets/setup/sfx_tip_in.wav"
    SFX_TIP_OUT = "./assets/setup/sfx_tip_out.wav"
    SFX_NAVIGATE = "./assets/setup/sfx_navigate.wav"
    SFX_CONFIRM = "./assets/setup/sfx_confirm.wav"

    def __init__(self) -> None:
        self._bgm = Playback()
        self._bgm.set_volume(0.0)
        self._sfx = Playback()
    def _play_sfx(self, path: str) -> None:
        if not os.path.exists(path):
            logger.warning(f"skipping sound effect {path}")
            return
        self._sfx.load_file(path)
        self._sfx.play()
    def start_bgm(self) -> None:
        if not os.path.exists(self.BGM_TRACK):
            logger.warning("no bgm file found, bgm will not play")
            return
        self._bgm.load_file(self.BGM_TRACK)
        self._bgm.loop_at_end(True)
        self._bgm.play()
    def sfx_tip_in(self) -> None: self._play_sfx(self.SFX_TIP_IN)
    def sfx_tip_out(self) -> None: self._play_sfx(self.SFX_TIP_OUT)
    def sfx_navigate(self) -> None: self._play_sfx(self.SFX_NAVIGATE)
    def sfx_confirm(self) -> None: self._play_sfx(self.SFX_CONFIRM)
    def teardown(self) -> None:
        if self._bgm.active:
            self._bgm.stop()
        if self._sfx.active:
            self._bgm.stop()