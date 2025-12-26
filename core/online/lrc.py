from requests import get

class LRCLyrics:
    @classmethod
    def get_lyrics(cls, track_name: str, artist_name: str, album_name: str, duration: int | float):
        response = get("https://lrclib.net/api/get", {
            "track_name": track_name,
            "artist_name": artist_name,
            "album_name": album_name,
            "duration": duration
        })
        if response.status_code != 200:
            return "something went wrong"
        
    
if __name__ == "__main__":
    print(LRCLyrics.get_lyrics("Cry", "Cigarettes After Sex", "Cry", 256))