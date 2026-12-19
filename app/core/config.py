import logging
from toml import load, dump
from pathlib import Path
from os.path import exists

__version__ = "v0.0.4"
logger = logging.getLogger(__name__)

class Configuration:
    config_path: str
    _data: dict

    def __init__(self, config_path: str = "config.toml"):
        logger.info("Initializing configuration manager...")
        self.config_path = config_path
        logger.info(f"Loading configuration from {config_path}...")
        if not exists(config_path):
            self._create_config(config_path)
        self._data = load(config_path)
        logger.info("Configuration loaded successfully")
    def save(self):
        with open(self.config_path, "w") as f:
            dump(self._data, f)
    def reset_config(self):
        self.first_start = True
        self.restore_to_original()
    def restore_to_original(self):
        self.remember = True
        self.resume = True
        self.library_path = str(Path.home() / "Music") # default home path -> Music folder
        self.library_update = 0
        self.volume = 100
        self.volume_interval = 5
        self.playback_interval = 10
        self.loop = False
        self.shuffle = False
        self.shuffle_algorithm = 0
        self.rich_presence = False
        self.lrc = False
        self.last_fm = False
        self.logging_level = 20
        self.color_scheme = 0
        self.theme = "textual-dark"
    def _create_config(self, config_path: str):
        self._data = {s: {} for s in ("startup", "library", "playback", "online", "debug", "appearance")}
        # shortcut: build info is hand-copied from utils/update_version.py's config, bump both together
        self._data["build"] = {"version": "v0.0.1", "revision": 10, "number": 291, "flag": "A"}
        self.reset_config() # setters fill every section and save() writes the file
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
