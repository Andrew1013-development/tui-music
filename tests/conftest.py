import logging
from os.path import join

import pytest

from app.core.database import Database
from app.core.models import Song, Album, Playlist
from app.core.online import last_fm

@pytest.fixture(autouse=True)
def restore_log_level():
    """The app sets the root logger's level from config.toml (at launch and from Settings): put it back after each test."""
    level = logging.root.level
    yield
    logging.root.setLevel(level)

class FakeKeychain:
    """Stands in for the keyring module. While broken, every call raises, as keyring's do on a system without a keychain."""
    def __init__(self):
        self.passwords = {}
        self.broken = False
    def _use(self, *args):
        if self.broken:
            raise RuntimeError(f"no keychain for {args}")  # may hold the key, so a test sees it if this text is logged
    def get_password(self, service, username):
        self._use(service, username)
        return self.passwords.get((service, username))
    def set_password(self, service, username, password):
        self._use(service, username, password)
        self.passwords[service, username] = password
    def delete_password(self, service, username):
        self._use(service, username)
        del self.passwords[service, username]  # raises for a missing entry, as keyring does

@pytest.fixture(autouse=True)
def fake_keychain(tmp_path, monkeypatch) -> FakeKeychain:
    """No test reaches last.fm, the real keychain or the developer's API key: tests run in the folder that holds the real .env."""
    def no_network(*args, **kwargs):
        raise AssertionError("a test tried to reach last.fm")
    monkeypatch.delenv("LASTFM_API_KEY", raising=False)
    monkeypatch.delenv("LASTFM_API_SECRET", raising=False)
    # set for good, not with monkeypatch: a thread that outlives its test must never find the real ones
    last_fm.ENV_FILE = str(tmp_path / ".env")
    last_fm.keyring = FakeKeychain()
    last_fm.LastFMNetwork = no_network
    return last_fm.keyring

@pytest.fixture
def db(tmp_path) -> Database:
    db_path = join(tmp_path, "database.db")
    return Database(db_path=db_path)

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
