import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, auto
from os.path import basename

from .models import Song

BATCH = 50 # the most plays last.fm takes in one request
MIN_DURATION = 30.0 # seconds; last.fm takes only longer songs
FIRST_WAIT = 60 # seconds
MAX_WAIT = 1800
DAILY_LIMIT = 5 # an ignoredMessage code

@dataclass(frozen=True)
class Scrobble:
    """One play as last.fm is told about it. It holds the text, not a song id: ids restart after a purge."""
    artist: str
    title: str
    started_at: int # Unix seconds, UTC
    album: str = ""
    album_artist: str = "" # "" when it isn't sent
    track_number: int | None = None
    duration: int | None = None # whole seconds

class Verdict(Enum):
    """What to do after last.fm answers a request with an error."""
    RETRY = auto() # send the same again later
    SIGN_IN = auto() # the session is no longer accepted
    KEY_REFUSED = auto() # the API key or secret is wrong or suspended
    UNKNOWN = auto() # one of the plays may be the cause: send them one at a time

VERDICTS = {
    **dict.fromkeys((8, 11, 16, 29, 500, 502, 503, 504), Verdict.RETRY), # pylast reports HTTP 5xx as an error code
    **dict.fromkeys((4, 9, 14, 15, 17), Verdict.SIGN_IN),
    **dict.fromkeys((10, 13, 26), Verdict.KEY_REFUSED),
}

def eligible(song: Song) -> bool:
    """Whether last.fm accepts plays of the song: it needs an artist, a title from its tags and a known length over 30 s."""
    return bool(
        (song.artist or "").strip()
        and song.title.strip()
        and song.title != basename(song.filepath) # Song.from_file's fallback for a missing title
        and song.duration > MIN_DURATION
    )

def to_scrobble(song: Song, started_at: float) -> Scrobble:
    """
    :param song: an eligible song
    :param started_at: Unix time at which this pass through the song started
    """
    artist = song.artist.strip()
    album_artist = (song.album_artist or "").strip()
    # import fills a missing album artist with the song's first artist, so "Tyler" may be a guess for "Tyler, The Creator"
    if album_artist in (artist, artist.split(",")[0].strip()):
        album_artist = ""
    # tags hold "3/12" too; one over 9 digits is corrupt, and SQLite makes a float of a number too big for its integers
    track = None if isinstance(song.track_number, float) else re.match(r"\s*(\d{1,9})(?!\d)", str(song.track_number))
    return Scrobble(
        artist=artist,
        title=song.title.strip(),
        started_at=int(started_at),
        album=(song.album or "").strip(),
        album_artist=album_artist,
        track_number=(int(track[1]) or None) if track else None,
        duration=int(song.duration) or None,
    )

def request_params(scrobbles: Sequence[Scrobble]) -> dict[str, str | int]:
    """The parameters of one track.scrobble request, for at most BATCH plays. Unknown fields are left out."""
    params = {}
    for i, scrobble in enumerate(scrobbles):
        fields = {
            "artist": scrobble.artist,
            "track": scrobble.title,
            "timestamp": scrobble.started_at,
            "album": scrobble.album,
            "albumArtist": scrobble.album_artist,
            "trackNumber": scrobble.track_number,
            "duration": scrobble.duration,
        }
        params |= {f"{name}[{i}]": value for name, value in fields.items() if value not in ("", None)}
    return params

def verdict(code: int) -> Verdict:
    """:param code: a last.fm error code, or an HTTP status"""
    return VERDICTS.get(code, Verdict.UNKNOWN)

def keep_ignored(code: int) -> bool:
    """Whether a play last.fm ignored is worth sending again: only one over the daily limit is.

    :param code: the ignoredMessage code, not 0 (0 means accepted)
    """
    return code == DAILY_LIMIT

def retry_wait(failures: int) -> float:
    """
    :param failures: how many sends in a row have failed, at least 1
    :return: seconds to wait before the next one
    """
    return min(FIRST_WAIT * 2 ** (failures - 1), MAX_WAIT)
