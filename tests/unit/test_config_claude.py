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
        assert cf.last_fm_user == ""  # an older config has none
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
            ("last_fm_user", "ann"),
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

class TestConfigurationSession:
    """The song and position at the last quit, for startup.remember and startup.resume."""
    def test_a_fresh_install_has_no_session(self, tmp_path):
        cf = Configuration(str(tmp_path / "config.toml"))
        assert (cf.last_song_id, cf.last_position) == (0, 0.0)
    def test_an_older_config_gets_an_empty_session(self, config_file):
        assert (Configuration(config_file).last_song_id, Configuration(config_file).last_position) == (0, 0.0)
    def test_save_session_persists_song_and_position(self, config_file):
        Configuration(config_file).save_session(7, 83.5)
        reloaded = Configuration(config_file)
        assert (reloaded.last_song_id, reloaded.last_position) == (7, 83.5)
    def test_restore_to_original_forgets_the_session(self, config_file):
        cf = Configuration(config_file)
        cf.save_session(7, 83.5)
        cf.restore_to_original()  # Reset: the library is emptied, so the song id means nothing
        assert (Configuration(config_file).last_song_id, Configuration(config_file).last_position) == (0, 0.0)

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

class TestDamagedConfigRecovery:
    """A damaged config.toml must never stop the app from starting: it fails in Configuration, before any screen can help.
    First-setup plan M1 (docs/FIRST_SETUP_PLAN.md, S2)."""
    def test_empty_config_is_replaced_with_defaults(self, tmp_path):
        config_path = tmp_path / "config.toml"
        config_path.write_text("")  # what a kill during the old truncate-then-dump save left behind

        cf = Configuration(str(config_path))

        assert cf.first_start is True
        assert cf.library_path == str(Path.home() / "Music")
        assert Configuration(str(config_path)).volume == 100  # the defaults were written, so it loads again
    def test_partial_config_keeps_values_and_fills_missing_keys(self, tmp_path):
        config_path = tmp_path / "config.toml"
        config_path.write_text(f'[startup]\nfirst_start = false\n[library]\npath = "{tmp_path.as_posix()}"\n')

        cf = Configuration(str(config_path))

        assert cf.first_start is False
        assert cf.library_path == tmp_path.as_posix()
        assert cf.remember is True
        assert cf.volume == 100
        assert cf.theme == "textual-dark"
        assert cf.build_tuple == ("v0.0.1", 10, 291, "A")
        assert "[playback]" in config_path.read_text(encoding="utf-8")  # the filled keys were saved
    def test_section_that_is_not_a_table_is_replaced(self, tmp_path):
        config_path = tmp_path / "config.toml"
        config_path.write_text('playback = 5\n[startup]\nfirst_start = false\n')

        cf = Configuration(str(config_path))

        assert cf.first_start is False
        assert cf.volume == 100
    @pytest.mark.parametrize("content", [b"[startup\nfirst_start = tru", b"\x00\xff\xfe not toml \x81"])
    def test_corrupt_config_is_backed_up_and_replaced(self, tmp_path, content):
        config_path = tmp_path / "config.toml"
        config_path.write_bytes(content)

        cf = Configuration(str(config_path))

        backups = list(tmp_path.glob("config.toml.bad-*"))
        assert len(backups) == 1
        assert backups[0].read_bytes() == content
        assert cf.first_start is True
        assert Configuration(str(config_path)).first_start is True
    def test_failed_save_keeps_the_previous_file(self, config_file, monkeypatch):
        cf = Configuration(config_file)
        def failing_dump(data, f):
            f.write("[startup]\nfirst")  # half written, as when the disk fills up
            raise OSError("disk full")
        monkeypatch.setattr("app.core.config.dump", failing_dump)

        with pytest.raises(OSError):
            cf.volume = 50

        monkeypatch.undo()
        assert Configuration(config_file).volume == 100
        assert not os.path.exists(config_file + ".tmp")
    def test_reset_config_saves_once(self, config_file, monkeypatch):
        cf = Configuration(config_file)
        saves = []
        real_save = Configuration.save
        monkeypatch.setattr(Configuration, "save", lambda self: (saves.append(1), real_save(self)))

        cf.reset_config()

        assert len(saves) == 1
        reloaded = Configuration(config_file)
        assert reloaded.first_start is True
        assert reloaded.library_path == str(Path.home() / "Music")
    @pytest.mark.parametrize("library_path", ["D:/Música", "D:/音楽"])
    def test_non_ascii_values_round_trip(self, config_file, library_path):
        cf = Configuration(config_file)

        cf.library_path = library_path

        assert Configuration(config_file).library_path == library_path
    def test_config_saved_in_the_locale_encoding_is_read_and_rewritten_as_utf8(self, tmp_path, monkeypatch):
        # versions before M1 saved with open(path, "w"), which is cp1252 on Windows, but toml.load reads UTF-8
        monkeypatch.setattr("locale.getpreferredencoding", lambda do_setlocale=True: "cp1252")
        config_path = tmp_path / "config.toml"
        config_path.write_bytes('[startup]\nfirst_start = false\n[library]\npath = "D:/Música"\n'.encode("cp1252"))

        cf = Configuration(str(config_path))

        assert cf.library_path == "D:/Música"
        assert cf.first_start is False
        assert 'path = "D:/Música"' in config_path.read_bytes().decode("utf-8")
        assert not list(tmp_path.glob("config.toml.bad-*"))
