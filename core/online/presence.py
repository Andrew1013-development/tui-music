from pypresence.presence import Presence
from pypresence.types import ActivityType, StatusDisplayType

from core.models import Song

__version__ = "v0.0.1"

CLIENT_ID = "1450803210024648826"

class RichPresence:
    _id: str
    _rpc: Presence

    def __init__(self, client_id: str):
        self._id = client_id
        self._rpc = Presence(self._id)
        self._rpc.connect()
    def update(self, song: Song):
        self._rpc.update(
            activity_type=ActivityType.LISTENING,
            status_display_type=StatusDisplayType.STATE,
            state=song.title,
            details=song.artist,
        )

if __name__ == "__main__":
    rp = RichPresence(CLIENT_ID)
    try:
        while True:
            rp.update()
    except KeyboardInterrupt:
        print("ok")