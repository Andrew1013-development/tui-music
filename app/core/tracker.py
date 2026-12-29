from dataclasses import dataclass

SHORT_TRACK = 30.0 # seconds; tracks this short count a play only when they finish
MAX_THRESHOLD = 240.0

@dataclass(frozen=True)
class PlayCounted:
    song_id: int

@dataclass(frozen=True)
class Completed:
    song_id: int

class PlayTracker:
    """Decides when a song counts as played or completed (the last.fm rule).

    Call start() once the song is playing, then tick() a few times per second.
    Each pass through the song can count one play and one completion."""
    _song_id: int | None = None

    def start(self, song_id: int, duration: float) -> None:
        self._song_id = song_id
        self._short = 0 < duration <= SHORT_TRACK
        # 0.0 means the length is unknown (e.g. WAV files)
        self._threshold = min(duration / 2, MAX_THRESHOLD) if duration > 0 else SHORT_TRACK
        self._last_tick: float | None = None # None unless the song was playing at the last tick
        self._new_pass()
    def _new_pass(self) -> None:
        self._listened = 0.0
        self._counted = False
        self._position = 0.0
    def stop(self) -> None:
        """Forget the song without completing it."""
        self._song_id = None
    def seeked(self, position: float) -> None:
        """Call right after a seek, so a jump back isn't taken for a loop."""
        self._position = position
    def tick(self, now: float, position: float, playing: bool, active: bool) -> list[PlayCounted | Completed]:
        """
        :param now: a monotonic clock, in seconds
        :param active: True while playing or paused, False once the song has ended
        """
        if self._song_id is None:
            return []
        song_id = self._song_id
        events = []
        # wall-clock time, not position, so seeking adds nothing
        if playing and self._last_tick is not None:
            self._listened += now - self._last_tick
        self._last_tick = now if playing else None
        looped = active and position < self._position
        finished = looped or not active
        if not self._counted and (finished if self._short else self._listened >= self._threshold):
            self._counted = True
            events.append(PlayCounted(song_id))
        if finished:
            events.append(Completed(song_id))
            self._new_pass()
        self._position = position
        if not active:
            self.stop()
        return events
