import time
import logging
from threading import Thread
from queue import Queue, Empty
from pypresence.presence import Presence
from pypresence.types import ActivityType, StatusDisplayType

from core.models import Song

CLIENT_ID = "1450803210024648826"

__version__ = "v0.0.1"
logger = logging.getLogger(__name__)

class TimeSpan:
    def __init__(self, duration: float):
        self.start = time.time()
        self.end = self.start + duration

class RichPresence:
    _song: Song
    _last_progress: float

    def __init__(self, client_id: str):
        self._id = client_id
        self._queue: Queue[tuple[Song | None, float]] = Queue()
        self._running = True
        
        self._thread = Thread(target=self._worker, daemon=True)
        self._thread.start()
        logger.info("RPC thread started")
    def _worker(self):
        self._rpc = Presence(self._id)
        try:
            self._rpc.connect()
            logger.info("RPC connected successfully")
        except Exception as e:
            logger.error(e)

        while self._running:
            try:
                song, progress = self._queue.get(timeout=1.0)
                if song is None:
                    break
                current_time = time.time()
                self._rpc.update(
                    activity_type=ActivityType.LISTENING,
                    status_display_type=StatusDisplayType.STATE,
                    name=song.artist,
                    details=song.title,
                    state=song.artist,
                    start=int(current_time - progress), # enable DRP's Spotify-like progress bar
                    end=int(current_time - progress + song.duration), # enable DRP's Spotify-like progress bar
                )
                self._queue.task_done()
            except Empty:
                continue
            except Exception as e:
                logger.error(e)

        try:
            self._rpc.close()
            logger.info("RPC terminated gracefully")
        except Exception as e:
            logger.error(e)
    def update(self, song: Song, progress: float = 0.0):
        logger.info(f"queueing song {song.title} to RPC")
        self._queue.put((song, progress))
        self._song = song
        self._last_progress = progress
    def pause(self):
        logger.info("terminating update queue to RPC")
    def resume(self):
        logger.info("resuming update queue to RPC")
    def shutdown(self):
        self._running = False
        self._queue.put((None, -1.0))
        self._thread.join(timeout=2.0)
