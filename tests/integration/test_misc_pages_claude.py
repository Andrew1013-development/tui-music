from importlib.metadata import version
from platform import python_version

from app.ui.pages.about import LIBRARIES, AboutPage, installed_version
from app.ui.pages.statistics import StatisticsPage


class TestAboutPage:
    async def test_version_string_is_built_from_config(self, make_harness_app, fake_db, real_cf):
        app = make_harness_app(AboutPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            version = app.query_one("#version")
            # real_cf's temp config.toml (see tests/integration/conftest.py)
            # uses build = {version: v0.0.1, revision: 10, number: 291, flag: A}
            assert version.content == "Version v0.0.1 (Revision 10, Build 291-A)"
    async def test_versions_are_read_from_the_installed_packages(self, make_harness_app, fake_db, real_cf):
        app = make_harness_app(AboutPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert app.query_one("#python_version").content == f"Running on Python {python_version()}"
            assert [str(s.content) for s in app.query(".library")] == [f"{name} {version(name)}" for name in LIBRARIES]
    def test_a_missing_package_shows_not_installed(self):
        assert installed_version("no-such-package-tuimusic") == "not installed"


class TestStatisticsPage:
    async def test_renders_all_db_aggregate_properties(self, make_harness_app, fake_db, real_cf, tmp_path):
        music_dir = tmp_path / "music_library"
        music_dir.mkdir()
        real_cf.library_path = str(music_dir)
        fake_db.plays = 42
        fake_db.completions = 10
        fake_db.library_count = 7
        fake_db.library_duration = 754.0  # 12 minutes 34 seconds
        fake_db.listened = 8108.4  # 2 hours 15 minutes 8 seconds

        app = make_harness_app(StatisticsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert app.query_one("#listen_time").content == "Listening time: 2 hours 15 minutes 8 seconds"
            assert app.query_one("#plays").content == "Total plays: 42 plays"
            assert app.query_one("#completions").content == "Total completions: 10 completions"
            assert app.query_one("#library_count").content == "Library size: 7 songs"
            assert app.query_one("#library_duration").content == "Library runtime: 12 minutes 34 seconds"
    async def test_library_size_reflects_real_files_on_disk(self, make_harness_app, fake_db, real_cf, tmp_path):
        # folder_size() does a real os.walk over cf.library_path -- no
        # mocking, per the user's explicit decision for this page. Uses a
        # dedicated subdirectory (not the same tmp_path that real_cf's
        # own config.toml lives in) so the byte count is exact and not
        # inflated by the config file itself.
        music_dir = tmp_path / "music_library"
        music_dir.mkdir()
        (music_dir / "song1.mp3").write_bytes(b"x" * 1000)
        (music_dir / "song2.mp3").write_bytes(b"y" * 2000)
        real_cf.library_path = str(music_dir)
        fake_db.plays = 0
        fake_db.completions = 0
        fake_db.library_count = 0
        fake_db.library_duration = 0.0
        fake_db.listened = 0.0

        app = make_harness_app(StatisticsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert app.query_one("#library_size").content == "Storage usage: 3.0KB"
    async def test_library_size_counts_nested_subdirectories(self, make_harness_app, fake_db, real_cf, tmp_path):
        music_dir = tmp_path / "music_library"
        (music_dir / "Artist" / "Album").mkdir(parents=True)
        (music_dir / "Artist" / "Album" / "track.flac").write_bytes(b"z" * 500)
        real_cf.library_path = str(music_dir)
        fake_db.plays = 0
        fake_db.completions = 0
        fake_db.library_count = 0
        fake_db.library_duration = 0.0
        fake_db.listened = 0.0

        app = make_harness_app(StatisticsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert app.query_one("#library_size").content == "Storage usage: 500 bytes"
    async def test_system_info_reports_real_runtime(self, make_harness_app, fake_db, real_cf, tmp_path):
        real_cf.library_path = str(tmp_path)
        fake_db.plays = 0
        fake_db.completions = 0
        fake_db.library_count = 0
        fake_db.library_duration = 0.0
        fake_db.listened = 0.0

        app = make_harness_app(StatisticsPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            assert app.query_one("#python_info").content.startswith("Python runtime: Python 3.")
            assert app.query_one("#os_info").content.startswith("OS: ")
