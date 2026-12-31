from dataclasses import dataclass, field

SHORT_TRACK = 30.0 # seconds; tracks this short count a play only when they finish
MAX_THRESHOLD = 240.0
SAVE_EVERY = 30.0 # seconds of listening; at most this much is lost if the app closes mid-song

@dataclass(frozen=True)
class Started:
    song_id: int

@dataclass(frozen=True)
class PlayCounted:
    song_id: int
    started: float = field(compare=False) # monotonic: when this pass first played

@dataclass(frozen=True)
class Completed:
    song_id: int

@dataclass(frozen=True)
class Listened:
    """Wall-clock seconds spent playing the song since the last Listened event."""
    song_id: int
    seconds: float

class PlayTracker:
    """Decides when a song counts as played or completed (the last.fm rule).

    Call start() once the song is playing, then tick() a few times per second.
    Each pass through the song returns Started on its first tick with playing=True, and can count one play and one completion.
    Listening time is reported in Listened events: every SAVE_EVERY seconds, when a pass ends, and from flush()."""
    _song_id: int | None = None
    _unsaved: float = 0.0

    def start(self, song_id: int, duration: float) -> None:
        self._song_id = song_id
        self._short = 0 < duration <= SHORT_TRACK
        # 0.0 means the length is unknown (e.g. WAV files)
        self._threshold = min(duration / 2, MAX_THRESHOLD) if duration > 0 else SHORT_TRACK
        self._last_tick: float | None = None # None unless the song was playing at the last tick
        self._unsaved = 0.0
        self._new_pass()
    def _new_pass(self, started: float | None = None) -> None:
        self._listened = 0.0
        self._counted = False
        self._position = 0.0
        self._started = started # None until the pass plays
        self._announced = False
    def stop(self) -> None:
        """Forget the song without completing it. Unsaved listening time is dropped: call flush() first to keep it."""
        self._song_id = None
        self._unsaved = 0.0
    def flush(self) -> list[Listened]:
        """The listening time not yet reported, e.g. before another song starts."""
        if self._song_id is None or self._unsaved <= 0:
            return []
        event = Listened(self._song_id, self._unsaved)
        self._unsaved = 0.0
        return [event]
    def seeked(self, position: float) -> None:
        """Call right after a seek, so a jump back isn't taken for a loop."""
        self._position = position
    def tick(self, now: float, position: float, playing: bool, active: bool) -> list[Started | PlayCounted | Completed | Listened]:
        """
        :param now: a monotonic clock, in seconds
        :param active: True while playing or paused, False once the song has ended
        """
        if self._song_id is None:
            return []
        song_id = self._song_id
        events = []
        if playing and not self._announced:
            self._announced = True
            if self._started is None:
                self._started = now
            events.append(Started(song_id))
        # wall-clock time, not position, so seeking adds nothing
        if playing and self._last_tick is not None:
            self._listened += now - self._last_tick
            self._unsaved += now - self._last_tick
        self._last_tick = now if playing else None
        looped = active and position < self._position
        finished = looped or not active
        if not self._counted and (finished if self._short else self._listened >= self._threshold):
            self._counted = True
            # a very short song can end before any tick sees it playing
            events.append(PlayCounted(song_id, now if self._started is None else self._started))
        if finished or self._unsaved >= SAVE_EVERY:
            events += self.flush()
        if finished:
            events.append(Completed(song_id))
            self._new_pass(now) # after a loop the next pass is already playing, or was before a pause
        self._position = position
        if not active:
            self.stop()
        return events
