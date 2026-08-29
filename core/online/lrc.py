import logging
from dataclasses import dataclass
from requests import get
from re import search, split

__version__ = "v0.0.1"
logger = logging.getLogger(__name__)

def parse_time(timestamp: str) -> float:
    minute = int(timestamp[0:2])
    second = float(timestamp[3:8])
    return minute * 60.0 + second

@dataclass
class LRCLyric:
    time: float
    lyric: str
    index: int

    def __repr__(self) -> str:
        return f"{self.index} ({self.time}s): {self.lyric}"

class LRC:
    @classmethod
    def get_lyrics(cls, track_name: str, artist_name: str, album_name: str, duration: int | float) -> str:
        """
        Get a song's lyrics from LRCLIB

        Note: time-synced lyrics will be returned by default, plain lyrics will only be returned if there is no time-synced lyrics for the song
        
        :param track_name: Name of the song
        :type track_name: str
        :param artist_name: Song's main artist
        :type artist_name: str
        :param album_name: Song's album
        :type album_name: str
        :param duration: Duration of the song in seconds (required by LRCLIB)
        :type duration: int | float
        """
    
        response = get("https://lrclib.net/api/get", {
            "track_name": track_name,
            "artist_name": artist_name,
            "album_name": album_name,
            "duration": duration
        })
        match response.status_code:
            case 404:
                raise KeyError("Failed to find specified track")
            case 200:
                lyrics = response.json()
                if not lyrics["syncedLyrics"]:
                    return lyrics["plainLyrics"]
                return lyrics["syncedLyrics"]
            case _:
                raise Exception("Something went wrong")
    @classmethod
    def get_lyrics_cached(cls, id: int) -> str:
        response = get("https://lrclib.net/api/get", {
            "id": id
        })
        match response.status_code:
            case 404:
                raise KeyError("Failed to find specified track")
            case 200:
                lyrics = response.json()
                if not lyrics["syncedLyrics"]:
                    return lyrics["plainLyrics"]
                return lyrics["syncedLyrics"]
            case _:
                raise Exception("Something went wrong")
    @classmethod
    def parse_lyrics(cls, lyrics: str) -> list[LRCLyric]:
        lrc_lines = []
        lines = lyrics.split("\n")
        print(lines)
        for line in enumerate(lines):
            if search(r"\[\d{2}:\d{2}.\d{2}\]\s+([\s\S]+)", line[1]):
                lrc_lines.append(LRCLyric(parse_time(line[1][1:9]), line[1][11:], line[0]))
            #else:
            #    lrc_lines.append(LRCLyric(360000.0, line[1], line[0]))
        return lrc_lines

if __name__ == "__main__":
    #print(LRC.parse_lyrics(
    #    LRC.get_lyrics("melt", "the neverminds", "", 298)
    #))
    l = LRC.get_lyrics("Anh Là Ai", "Phuong Ly", "", 257.0448979591837)
    print(l)
    print(LRC.parse_lyrics(l))