from just_playback import Playback
import logging
from math import log10

__version__ = "v0.0.2"
logger = logging.getLogger(__name__)

class AudioPlayback:
    _playback: Playback
    
    def __init__(self) -> None:
        self._playback = Playback()
    def play(self, path: str) -> None:
        self._playback.load_file(path)
        self._playback.play()
    def pause(self) -> None:
        self._playback.pause()
    def resume(self) -> None:
        self._playback.resume()
    def stop(self) -> None:
        self._playback.stop()
    def seek(self, delta: float) -> None:
        self._playback.seek(self._playback.curr_pos + delta)
    def set_volume(self, volume: int) -> None:
        # volume [0, 100] -> [0.0, 1.0]
        self._playback.set_volume(volume / 100)
    def toggle_loop(self, enabled: bool) -> None:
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
