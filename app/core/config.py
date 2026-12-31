import locale
import logging
import os
from datetime import datetime
from toml import loads, dump, TomlDecodeError
from pathlib import Path
from os.path import exists

__version__ = "v0.0.5"
logger = logging.getLogger(__name__)

def _defaults() -> dict:
    """Every section and key, with a fresh install's values."""
    return {
        "startup": {"first_start": True, "remember": True, "resume": True},
        "library": {"path": str(Path.home() / "Music"), "update": 0},
        "playback": {"volume": 100, "volume_interval": 5, "playback_interval": 10, "loop": False, "shuffle": False, "shuffle_algorithm": 0},
        "online": {"rich_presence": False, "lrc": False, "last_fm": False, "last_fm_user": ""}, # last_fm_user "" means nobody is signed in
        "debug": {"logging_level": 20},
        "appearance": {"color_scheme": 0, "theme": "textual-dark"},
        "session": {"song_id": 0, "position": 0.0}, # where the last quit left off; song_id 0 means none
        # the build info lives only here; bump it by hand (number = days since 2025-12-07, see CLAUDE.md)
        "build": {"version": "v0.0.1", "revision": 10, "number": 291, "flag": "A"},
    }

class Configuration:
    """
    Typed settings over config.toml; every setter saves.

    A missing, empty, partial or corrupt file never stops the app: missing keys get their defaults,
    and a file that cannot be read is kept as config.toml.bad-<time> and replaced with defaults (so first setup runs).
    """
    config_path: str
    _data: dict

    def __init__(self, config_path: str = "config.toml"):
        logger.info(f"Loading configuration from {config_path}...")
        self.config_path = config_path
        self._data, rewrite = self._load()
        if self._fill_missing() or rewrite:
            self.save()
        logger.info("Configuration loaded successfully")
    def _load(self) -> tuple[dict, bool]:
        """The file's tables, or {} if it is missing or unreadable, and whether it must be rewritten as UTF-8."""
        if not exists(self.config_path):
            return {}, False
        raw = Path(self.config_path).read_bytes()
        # before v0.0.5, save() wrote the locale encoding (cp1252 on Windows), but toml reads UTF-8
        for encoding, rewrite in (("utf-8-sig", False), (locale.getpreferredencoding(False), True)):
            try:
                return loads(raw.decode(encoding)), rewrite
            except (UnicodeDecodeError, TomlDecodeError):
                pass
        backup = f"{self.config_path}.bad-{datetime.now():%Y%m%d-%H%M%S}"
        os.replace(self.config_path, backup)
        logger.warning(f"{self.config_path} could not be read, so it was moved to {backup} and replaced with defaults")
        return {}, False
    def _fill_missing(self) -> bool:
        """Add missing sections and keys from the defaults, keeping every value the file has. Returns whether anything was added."""
        added = False
        for section, values in _defaults().items():
            if not isinstance(self._data.get(section), dict):
                self._data[section] = {}
            for key, value in values.items():
                if key not in self._data[section]:
                    self._data[section][key] = value
                    added = True
        return added
    def save(self):
        """Write a temp file, then swap it in, so a failed write leaves the old file whole."""
        tmp_path = f"{self.config_path}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                dump(self._data, f)
            os.replace(tmp_path, self.config_path)
        except BaseException:
            if exists(tmp_path):
                os.remove(tmp_path)
            raise
    def reset_config(self):
        self._data["startup"]["first_start"] = True
        self.restore_to_original()
    def restore_to_original(self):
        """Default every setting except first_start and the build info, in one save."""
        first_start = self.first_start
        for section, values in _defaults().items():
            if section != "build":
                self._data[section].update(values)
        self._data["startup"]["first_start"] = first_start
        self.save()
    # startup settings
    @property
    def first_start(self) -> bool:
        return self._data["startup"]["first_start"]
    @first_start.setter
    def first_start(self, status: bool):
        self._data["startup"]["first_start"] = status
        self.save()
    @property
    def remember(self) -> bool:
        return self._data["startup"]["remember"]
    @remember.setter
    def remember(self, enabled: bool):
        self._data["startup"]["remember"] = enabled
        self.save()
    @property
    def resume(self) -> bool:
        return self._data["startup"]["resume"]
    @resume.setter
    def resume(self, enabled: bool):
        self._data["startup"]["resume"] = enabled
        self.save()
    # the last session, for remember and resume
    @property
    def last_song_id(self) -> int:
        return self._data["session"]["song_id"]
    @property
    def last_position(self) -> float:
        return self._data["session"]["position"]
    def save_session(self, song_id: int, position: float):
        """Keep the song (0 for none) and position for the next launch, in one save."""
        self._data["session"].update(song_id=song_id, position=position)
        self.save()
    # library settings
    @property
    def library_path(self) -> str:
        return self._data["library"]["path"]
    @library_path.setter
    def library_path(self, library_path: str):
        self._data["library"]["path"] = library_path
        self.save()
    @property
    def library_update(self) -> int:
        return self._data["library"]["update"]
    @library_update.setter
    def library_update(self, library_update: int):
        self._data["library"]["update"] = library_update
        self.save()
    # playback settings
    @property
    def volume(self) -> int:
        return self._data["playback"]["volume"]
    @volume.setter
    def volume(self, volume: int):
        self._data["playback"]["volume"] = volume
        self.save()
    @property
    def volume_interval(self) -> int:
        return self._data["playback"]["volume_interval"]
    @volume_interval.setter
    def volume_interval(self, volume_interval: int):
        self._data["playback"]["volume_interval"] = volume_interval
        self.save()
    @property
    def playback_interval(self) -> int:
        return self._data["playback"]["playback_interval"]
    @playback_interval.setter
    def playback_interval(self, playback_interval: int):
        self._data["playback"]["playback_interval"] = playback_interval
        self.save()
    @property
    def loop(self) -> bool:
        return self._data["playback"]["loop"]
    @loop.setter
    def loop(self, enabled: bool):
        self._data["playback"]["loop"] = enabled
        self.save()
    @property
    def shuffle(self) -> bool:
        return self._data["playback"]["shuffle"]
    @shuffle.setter
    def shuffle(self, enabled: bool):
        self._data["playback"]["shuffle"] = enabled
        self.save()
    @property
    def shuffle_algorithm(self) -> int:
        return self._data["playback"]["shuffle_algorithm"]
    @shuffle_algorithm.setter
    def shuffle_algorithm(self, shuffle_algorithm: int):
        self._data["playback"]["shuffle_algorithm"] = shuffle_algorithm
        self.save()
    # online settings
    @property
    def rich_presence(self) -> bool:
        return self._data["online"]["rich_presence"]
    @rich_presence.setter
    def rich_presence(self, enabled: bool):
        self._data["online"]["rich_presence"] = enabled
        self.save()
    @property
    def lrc(self) -> bool:
        return self._data["online"]["lrc"]
    @lrc.setter
    def lrc(self, enabled: bool):
        self._data["online"]["lrc"] = enabled
        self.save()
    @property
    def last_fm(self) -> bool:
        return self._data["online"]["last_fm"]
    @last_fm.setter
    def last_fm(self, enabled: bool):
        self._data["online"]["last_fm"] = enabled
        self.save()
    @property
    def last_fm_user(self) -> str:
        return self._data["online"]["last_fm_user"]
    @last_fm_user.setter
    def last_fm_user(self, username: str):
        self._data["online"]["last_fm_user"] = username
        self.save()
    @property
    def logging_level(self):
        return self._data["debug"]["logging_level"]
    @logging_level.setter
    def logging_level(self, logging_level: int):
        self._data["debug"]["logging_level"] = logging_level
        self.save()
    @property
    def color_scheme(self):
        return self._data["appearance"]["color_scheme"]
    @color_scheme.setter
    def color_scheme(self, color_scheme: int):
        self._data["appearance"]["color_scheme"] = color_scheme
        self.save()
    @property
    def theme(self):
        return self._data["appearance"]["theme"]
    @theme.setter
    def theme(self, theme: str):
        self._data["appearance"]["theme"] = theme
        self.save()
    # build information
    @property
    def build_tuple(self) -> tuple[str, int, int, str]:
        return (self._data["build"]["version"], self._data["build"]["revision"], self._data["build"]["number"], self._data["build"]["flag"])
    @property
    def build_string(self) -> str:
        build_tuple = self.build_tuple
        return f"Version {build_tuple[0]} (Revision {build_tuple[1]}, Build {build_tuple[2]}-{build_tuple[3]})"
