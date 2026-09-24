from just_playback import Playback
import logging
import os

__version__ = "v0.0.3"
logger = logging.getLogger(__name__)

class AudioPlayback:
    _playback: Playback
    
    def __init__(self) -> None:
        logger.info("Initializing audio playback device")
        self._playback = Playback()
    def play(self, path: str) -> None:
        logger.info(f"Playing file {path}")
        self._playback.load_file(path)
        self._playback.play()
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
    _bgm_volume: float # 0.0 -> 1.0
    _sfx: Playback

    # asset paths
    BGM_TRACK = "./assets/setup/bgm.mp3"
    SFX_TIP_IN = "./assets/setup/sfx_tip_in.wav"
    SFX_TIP_OUT = "./assets/setup/sfx_tip_out.wav"
    SFX_NAVIGATE = "./assets/setup/sfx_navigate.wav"
    SFX_CONFIRM = "./assets/setup/sfx_confirm.wav"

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
        self._set_bgm_volume(0.0)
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
    def _set_bgm_volume(self, vol: float):
        self._bgm_volume = vol
        self._bgm.set_volume(vol)

if __name__ == "__main__":
    ap2 = AudioPlayback()
    ap2.play("E:\\python\\testlibrary\\mp3_midnightdaydream_askmeagainsometime_inst_full.mp3")
    input("Press Enter to pause")
    ap2.pause()
    input("Press Enter to resume")
    ap2.resume()
    input("Press Enter to seek 25 seconds forward")
    print(ap2.current_time)
    ap2.seek(25.0)
    print(ap2.current_time)
    input("Press Enter to set volume to 25%")
    ap2.set_volume(25)
    input("Press Enter to stop")
    ap2.stop()
