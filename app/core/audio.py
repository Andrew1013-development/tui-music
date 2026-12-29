from just_playback import Playback
import logging
import os
from pathlib import Path

__version__ = "v0.0.3"
logger = logging.getLogger(__name__)

class AudioPlayback:
    _playback: Playback
    
    def __init__(self) -> None:
        logger.info("Initializing audio playback device")
        self._playback = Playback()
    def play(self, path: str, position: float = 0.0, paused: bool = False) -> None:
        """Play the file from position seconds; paused loads it there, ready for resume()."""
        logger.info(f"Playing file {path} from {position} s{" (paused)" if paused else ""}")
        if not position and not paused:
            self._playback.load_file(path)
            self._playback.play()
            return
        volume = self._playback.volume
        self._playback.set_volume(0) # just_playback seeks only once the stream runs: load and start it silent, then jump
        try:
            self._playback.load_file(path)
            self._playback.play()
            if paused:
                self._playback.pause()
            self._playback.seek(position)
        finally:
            self._playback.set_volume(volume)
    def pause(self) -> None:
        logger.info("Pausing playback")
        self._playback.pause()
    def resume(self) -> None:
        logger.info("Resuming playback")
        self._playback.resume()
    def stop(self) -> None:
        logger.info("Stopping playback")
        self._playback.stop()
    def seek(self, delta: float) -> None:
        logger.info(f"Seeking playback {delta} seconds")
        self._playback.seek(self._playback.curr_pos + delta)
    def set_volume(self, volume: int | float) -> None:
        # volume [0, 100] -> [0.0, 1.0]
        logger.info(f"Setting volume to {volume}")
        self._playback.set_volume(volume / 100)
    def toggle_loop(self, enabled: bool) -> None:
        logger.info(f"Toggling loop to {enabled}")
        self._playback.loop_at_end(enabled)
    @property
    def active(self) -> bool:
        return self._playback.active
    @property
    def playing(self) -> bool:
        return self._playback.playing
    @property
    def current_time(self) -> float:
        return self._playback.curr_pos
    @property
    def loops_at_end(self) -> bool:
        return self._playback.loops_at_end

class SetupAudioPlayback:
    _bgm: Playback
    _sfx: Playback

    # asset paths, relative to this file so they work from any working directory
    ASSETS = Path(__file__).parent.parent / "assets" / "setup"
    BGM_TRACK = str(ASSETS / "bgm.mp3")
    BGM_VOLUME = 0.1
    SFX_CONFIRM = str(ASSETS / "sfx_confirm.wav")
    SFX_BACK = str(ASSETS / "sfx_back.wav")

    def __init__(self) -> None:
        self._bgm = Playback()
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
        self._bgm.set_volume(self.BGM_VOLUME)
        self._bgm.play()
    def sfx_confirm(self) -> None: self._play_sfx(self.SFX_CONFIRM)
    def sfx_back(self) -> None: self._play_sfx(self.SFX_BACK)
    def teardown(self) -> None:
        if self._bgm.active:
            self._bgm.stop()
        if self._sfx.active:
            self._sfx.stop()
        logger.info("setup audio stopped")
    def toggle_bgm_mute(self) -> None:
        self._bgm.set_volume(0.0 if self._bgm.volume else self.BGM_VOLUME)
