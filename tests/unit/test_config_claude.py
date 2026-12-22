import os
import pytest
from pathlib import Path

from app.core.config import Configuration

class TestConfigurationLoadsFromFile:
    """config_file (from conftest.py) provides a fully populated config.toml.
    These tests only cover the read path."""
    def test_startup_settings(self, config_file):
        cf = Configuration(config_file)
        assert cf.first_start is False
        assert cf.remember is True
        assert cf.resume is True
    def test_library_settings(self, config_file):
        cf = Configuration(config_file)
        assert cf.library_path == "E:\\python\\testlibrary"
        assert cf.library_update == 0
    def test_playback_settings(self, config_file):
        cf = Configuration(config_file)
        assert cf.volume == 100
        assert cf.volume_interval == 5
        assert cf.playback_interval == 10
        assert cf.loop is False
        assert cf.shuffle is False
        assert cf.shuffle_algorithm == 0
    def test_online_settings(self, config_file):
        cf = Configuration(config_file)
        assert cf.rich_presence is False
        assert cf.lrc is False
        assert cf.last_fm is False
    def test_debug_and_appearance_settings(self, config_file):
        cf = Configuration(config_file)
        assert cf.logging_level == 20
        assert cf.color_scheme == 0
        assert cf.theme == "textual-dark"
    def test_build_info(self, config_file):
        cf = Configuration(config_file)
        assert cf.build_tuple == ("v0.0.1", 10, 291, "A")
        assert cf.build_string == "Version v0.0.1 (Revision 10, Build 291-A)"

class TestConfigurationSettersPersist:
    """Every setter should both update the in-memory value *and* write
    through to disk, so a second Configuration instance pointed at the
    same file sees the change."""
    @pytest.mark.parametrize(
        "attr, value",
        [
            ("remember", False),
            ("resume", False),
            ("library_path", "/mnt/music"),
            ("library_update", 2),
            ("volume", 42),
            ("volume_interval", 10),
            ("playback_interval", 30),
            ("loop", True),
            ("shuffle", True),
            ("shuffle_algorithm", 1),
            ("rich_presence", True),
            ("lrc", True),
            ("last_fm", True),
            ("logging_level", 10),
            ("color_scheme", 2),
            ("theme", "nord"),
        ],
    )
    def test_setter_persists_across_instances(self, config_file, attr, value):
        cf = Configuration(config_file)
        setattr(cf, attr, value)

        reloaded = Configuration(config_file)
        assert getattr(reloaded, attr) == value
    def test_first_start_setter_persists(self, config_file):
        cf = Configuration(config_file)
        cf.first_start = True

        reloaded = Configuration(config_file)
        assert reloaded.first_start is True

class TestConfigurationResetAndRestore:
    def test_reset_config_sets_first_start_true(self, config_file):
        cf = Configuration(config_file)
        cf.reset_config()
        assert cf.first_start is True
    def test_restore_to_original_resets_playback_defaults(self, config_file):
        cf = Configuration(config_file)
        cf.volume = 5
        cf.shuffle = True
        cf.theme = "gruvbox"

        cf.restore_to_original()

        assert cf.volume == 100
        assert cf.shuffle is False
        assert cf.theme == "textual-dark"
    def test_restore_to_original_uses_home_music_directory(self, config_file):
        cf = Configuration(config_file)
        cf.restore_to_original()
        assert cf.library_path == str(Path.home() / "Music")

class TestFreshInstallBootstrap:
    """These exercise Configuration(path) when config.toml genuinely does
    not exist yet -- the exact situation the app is in on a real first
    run, before the first-setup wizard has written anything."""
    def test_bootstraps_defaults_when_file_does_not_exist(self, tmp_path):
        config_path = str(tmp_path / "config.toml")
        assert not os.path.exists(config_path)

        cf = Configuration(config_path)

        assert cf.first_start is True
        assert cf.volume == 100
        assert cf.theme == "textual-dark"
