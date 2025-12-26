from dataclasses import dataclass, field, fields, asdict
from os.path import join, splitext
from typing import Optional, List, Dict, Any
from mutagen.mp3 import MP3, HeaderNotFoundError
from mutagen.flac import FLAC, FLACNoHeaderError
from mutagen.id3._util import ID3NoHeaderError
from core.helpers import process_frame

@dataclass
class Artist:
    name: str
    description: Optional[str] = None
    id: Optional[int] = None

@dataclass
class Album:
    name: str
    year: Optional[int] = None
    id: Optional[int] = None
    artist_id: Optional[int] = None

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
        extension = splitext(file)[1]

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
                    #print(f"MPEG format: MPEG-{song_info.version} Layer {song_info.layer}")
                    #print(f"channels: {song_info.channels}")
                    #print(f"bitrate: {song_info.bitrate} bps")
                    #print(f"sample rate: {song_info.sample_rate} Hz")
                    #print(f"encoder: {song_info.encoder_info}")

                    metadata = f.tags
                    title = process_frame(metadata.get("TIT2", file))
                    artist = process_frame(metadata.get("TPE1", ""))
                    album = process_frame(metadata.get("TALB", ""))
                    album_artist = process_frame(metadata.get("TPE2", ""))
                    track_number = process_frame(metadata.get("TRCK", 0))
                    year = process_frame(metadata.get("TDRC", None))
                except ID3NoHeaderError:
                    print("file has no ID3 metadata")
                except HeaderNotFoundError:
                    print("file has no MPEG metadata")
            case ".flac":
                try:
                    f = FLAC(path)
                    song_info = f.info
                    duration = song_info.length
                    #print(f"channels: {song_info.channels}")
                    #print(f"bitrate: {song_info.bitrate} bps")
                    #print(f"sample rate: {song_info.sample_rate} Hz")

                    metadata = f.tags
                except FLACNoHeaderError:
                    print("file has no FLAC metadata")
            case _:
                print("unsupported file")
        return Song(
            title=title, 
            artist=artist, 
            album=album, 
            album_artist=album_artist, 
            track_number=track_number, 
            plays=0,
            duration=duration, 
            filepath=path,
            year=year
        )
    
@dataclass
class Playlist:
    name: str
    created: str
    id: Optional[int] = None

if __name__ == "__main__":
    print(Song.from_file("会えない.mp3", "E:\\python\\testlibrary"))