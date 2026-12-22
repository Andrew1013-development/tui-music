import pytest
from os.path import join
from shutil import copy

from app.core.database import Database
from app.core.models import Song, Album, Playlist

@pytest.fixture
def db(tmp_path) -> Database:
    db_path = join(tmp_path, "database.db")
    schema_path = join(tmp_path, "schema.sql")
    copy("schema.sql", schema_path)
    return Database(db_path=db_path, schema_path=schema_path)

@pytest.fixture
def sample_song(tmp_path) -> Song:
    return Song(
        title="test title",
        artist="test artist",
        album="test album",
        album_artist="test artist",
        track_number=1,
        plays=10,
        completions=1,
        duration=15.0,
        filepath=join(tmp_path, "test song.mp3")
    )

@pytest.fixture
def config_file(tmp_path) -> str:
    config_path = join(tmp_path, "config.toml")
    with open(config_path, "w+") as f:
        f.write("""[startup]
first_start = false
remember = true
resume = true

[library]
path = "E:\\\\python\\\\testlibrary"
update = 0

[playback]
volume = 100
volume_interval = 5
playback_interval = 10
loop = false
shuffle = false
shuffle_algorithm = 0

[online]
rich_presence = false
lrc = false
last_fm = false

[debug]
logging_level = 20

[build]
version = "v0.0.1"
revision = 10
number = 291
flag = "A"

[appearance]
color_scheme = 0
theme = "textual-dark"
""")
    return config_path
