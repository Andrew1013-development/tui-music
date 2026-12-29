from dataclasses import dataclass, field, fields, asdict
from os.path import join, splitext
from pathlib import Path
from typing import Optional, List, Dict, Any
from logging import getLogger
from mutagen.mp3 import MP3, HeaderNotFoundError
from mutagen.flac import FLAC, FLACNoHeaderError
from mutagen.id3._util import ID3NoHeaderError
from mutagen import MutagenError

from .helpers import process_frame, process_frame_2

logger = getLogger(__name__)

@dataclass
class Artist:
    name: str
    description: Optional[str] = None

    id: Optional[int] = None

@dataclass
class Album:
    name: str
    artist: str
    
    year: Optional[int] = None
    tracks: Optional[int] = None # compute during queries
    duration: Optional[int] = None # compute during queries
    id: Optional[int] = None
    artist_id: Optional[int] = None

    def __str__(self) -> str:
        output = [f"-----{self.__class__.__name__}-----"]
        for field_info in fields(self):
            output.append(f"{field_info.name:<14}: {getattr(self, field_info.name)}")
        return "\n".join(output)
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

@dataclass
class Song:
    title: str
    #subtitle: str -> ID3 / TIT3
    artist: str
    album: str
    album_artist: str
    track_number: int # 0: not in any album, >= 1: in an album
    #genre: Optional[str] -> ID3 / TCON
    plays: int
    completions: int
    duration: float
    filepath: str 

    year: Optional[int] = None
    id: Optional[int] = None
    album_id: Optional[int] = None
    artist_ids: List[int] = field(default_factory=list)

    def __str__(self) -> str:
        output = [f"-----{self.__class__.__name__}-----"]
        for field_info in fields(self):
            output.append(f"{field_info.name:<14}: {getattr(self, field_info.name)}")
        return "\n".join(output)
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    @classmethod
    def from_file(cls, file: str, folder: str):
        path = join(folder, file)
        extension = splitext(file)[1].lower()

        title = file
        artist = album = album_artist = ""
        track_number = 0
        year = None
        duration = 0.0
        
        match extension:
            case ".mp3":
                try:
                    # NOTE: follow ID3 v2.4 field tags when reading information
                    f = MP3(path)
                    song_info = f.info
                    duration = song_info.length
                    metadata = f.tags
                    if metadata:
                        title = process_frame(metadata.get("TIT2", file))
                        artist = process_frame(metadata.get("TPE1", ""))
                        album = process_frame(metadata.get("TALB", ""))
                        album_artist = process_frame(metadata.get("TPE2", ""))
                        track_number = process_frame(metadata.get("TRCK", 0))
                        year = process_frame(metadata.get("TDRC", None))
                except ID3NoHeaderError:
                    logger.info("file has no ID3 metadata")
                except HeaderNotFoundError:
                    logger.info("file has no MPEG metadata")
                except MutagenError as e: # corrupt or unreadable file: keep filename fallback
                    logger.warning(f"cannot read {path}: {e}")
            case ".flac":
                try:
                    f = FLAC(path)
                    song_info = f.info
                    duration = song_info.length         
                    metadata = f.tags
                    if metadata:
                        title = process_frame_2(metadata.get("TITLE", file))
                        artist = process_frame_2(metadata.get("ARTIST", ""))
                        album = process_frame_2(metadata.get("ALBUM", ""))
                        album_artist = process_frame_2(metadata.get("ALBUMARTIST", ""))
                        track_number = process_frame_2(metadata.get("TRACKNUMBER", 0))
                        year_val = process_frame_2(metadata.get("DATE", None))
                        if year_val and year_val[:4].isdigit(): # DATE may be "2020-05-01"
                            year = int(year_val[:4])
                except FLACNoHeaderError:
                    logger.info("file has no FLAC metadata")
                except MutagenError as e: # corrupt or unreadable file: keep filename fallback
                    logger.warning(f"cannot read {path}: {e}")
            case _:
                print("unsupported file")
        return Song(
            title=title, 
            artist=artist, 
            album=album, 
            album_artist=album_artist, 
            track_number=track_number, 
            plays=0,
            completions=0,
            duration=duration, 
            filepath=path,
            year=year
        )
    
@dataclass
class Playlist:
    name: str
    description: str
    created: float # unix timestamp of creation
    
    tracks: Optional[int] = None # compute during queries
    duration: Optional[int] = None # compute during queries
    
    id: Optional[int] = None

    def __str__(self) -> str:
        output = [f"-----{self.__class__.__name__}-----"]
        for field_info in fields(self):
            output.append(f"{field_info.name:<14}: {getattr(self, field_info.name)}")
        return "\n".join(output)
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

if __name__ == "__main__":
    print(Song.from_file("会えない.mp3", "E:\\python\\testlibrary"))
    print(Song.from_file("Cipher_BGM.flac", "E:\\python\\testlibrary"))