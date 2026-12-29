import time
import logging
from dataclasses import dataclass
from threading import Thread
from queue import Queue, Empty
from typing import Callable

from pypresence.presence import Presence
from pypresence.types import ActivityType, StatusDisplayType

from ..models import Song

CLIENT_ID = "1450803210024648826"
# Discord accepts about 5 activity updates per 20 s. Changes closer together than this are merged, and the latest is sent.
MIN_INTERVAL = 4.0

__version__ = "v0.0.2"
logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class _Activity:
    song: Song | None # None clears the activity
    progress: float = 0.0
    paused: bool = False
    sent_at: float = 0.0 # wall clock when the state was queued, so a delayed send still shows the right position

_STOP = object()

class RichPresence:
    """
    Shows the current song on the user's Discord profile.

    Call it on state changes only: a new song, pause, resume, seek and stop. Discord draws the progress bar
    from the start and end timestamps, so playback needs no further updates. A background thread sends the
    latest state at most once per MIN_INTERVAL, so a burst of changes (skipping through songs) can't flood Discord.

    While disabled (the rich_presence setting is off), nothing connects to Discord and nothing is sent.
    The state methods still track the song, so enabling it mid-song shows what is playing.
    """
    _thread: Thread | None = None

    def __init__(self, client_id: str, enabled: bool = True, presence_factory: Callable[[str], Presence] = Presence, min_interval: float = MIN_INTERVAL):
        self._id = client_id
        self._factory = presence_factory
        self._min_interval = min_interval
        self._song: Song | None = None
        self._paused = False
        self._enabled = False
        self.set_enabled(enabled)
    @property
    def enabled(self) -> bool:
        return self._enabled
    def set_enabled(self, enabled: bool, progress: float = 0.0) -> None:
        """Connect to Discord and show the current song (at progress seconds), or clear the activity and disconnect."""
        if enabled == self._enabled:
            return
        self._enabled = enabled
        if enabled:
            self._queue: Queue = Queue() # a fresh one: the last thread's stop must not reach this one
            self._thread = Thread(target=self._worker, args=(self._queue,), daemon=True)
            self._thread.start()
            logger.info("RPC thread started")
            if self._song is not None:
                self._put(self._song, progress, paused=self._paused)
        else:
            # the clear goes before the stop, so the profile doesn't keep the last song;
            # not joined, so the Settings switch never waits on Discord
            self._queue.put(_Activity(None))
            self._queue.put(_STOP)
            self._thread = None
    # state changes, called from the app
    def update(self, song: Song, progress: float = 0.0):
        """A song started playing at progress seconds."""
        self._song, self._paused = song, False
        self._put(song, progress, paused=False)
    def pause(self, progress: float = 0.0):
        if self._song is not None:
            self._paused = True
            self._put(self._song, progress, paused=True)
    def resume(self, progress: float = 0.0):
        if self._song is not None:
            self._paused = False
            self._put(self._song, progress, paused=False)
    def seek(self, progress: float):
        """The position jumped (a seek, or a loop back to the start); the progress bar must move with it."""
        if self._song is not None:
            self._put(self._song, progress, paused=self._paused)
    def stop(self):
        """Playback ended: clear the activity."""
        self._song = None
        if self._enabled:
            self._queue.put(_Activity(None))
    def shutdown(self):
        if self._thread is not None:
            self._queue.put(_STOP)
            self._thread.join(timeout=2.0)
            self._thread = None
    def _put(self, song: Song, progress: float, paused: bool):
        if self._enabled:
            self._queue.put(_Activity(song, progress, paused, time.time()))
    # background thread
    def _worker(self, queue: Queue):
        rpc = self._factory(self._id)
        try:
            rpc.connect()
            logger.info("RPC connected successfully")
        except Exception as e:
            logger.error(e)

        pending: _Activity | None = None
        next_send = 0.0 # monotonic
        while True:
            if pending is not None and time.monotonic() >= next_send:
                self._send(rpc, pending)
                pending = None
                next_send = time.monotonic() + self._min_interval
            wait = 1.0 if pending is None else max(0.0, next_send - time.monotonic())
            try:
                item = queue.get(timeout=wait)
            except Empty:
                continue
            if item is _STOP:
                if pending is not None and pending.song is None:
                    self._send(rpc, pending) # a clear waiting out the rate limit still goes out before disconnecting
                break
            pending = item # only the latest state matters

        try:
            rpc.close()
            logger.info("RPC terminated gracefully")
        except Exception as e:
            logger.error(e)
    def _send(self, rpc: Presence, activity: _Activity):
        try:
            song = activity.song
            if song is None:
                rpc.clear()
                logger.info("RPC cleared")
                return
            timestamps = {}
            if not activity.paused:
                # where the song was when the state was queued, moved on by the time spent waiting to send
                start = activity.sent_at - activity.progress
                timestamps["start"] = int(start)
                if song.duration > 0: # unknown length: no end, so Discord shows elapsed time only
                    timestamps["end"] = int(start + song.duration)
            rpc.update(
                activity_type=ActivityType.LISTENING,
                status_display_type=StatusDisplayType.STATE,
                name=song.artist,
                details=song.title,
                state=f"{song.artist} (paused)" if activity.paused else song.artist,
                **timestamps, # start and end draw Discord's Spotify-like progress bar
            )
            logger.info(f"RPC showing {song.title}{" (paused)" if activity.paused else ""}")
        except Exception as e:
            logger.error(e)
