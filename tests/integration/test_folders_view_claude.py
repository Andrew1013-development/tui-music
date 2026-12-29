from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from textual.widgets import DirectoryTree

from app.ui.pages.folders import FoldersPage, FoldersTree, FileDetails


FMT = "%d/%m/%Y %I:%M %p"

ALL_FIELD_IDS = [
    "filename", "filesize", "filetype", "format", "channels", "bitrate",
    "sample_rate", "encoder", "date_modified", "date_created", "date_added", "filepath",
]


class TestFoldersTreeFilterPaths:
    def test_keeps_directories_regardless_of_name(self):
        tree = FoldersTree.__new__(FoldersTree)
        paths = [Path("Some Artist"), Path("2020 - Some Album")]
        assert tree.filter_paths(paths) == paths
    def test_keeps_mp3_and_flac_files(self):
        tree = FoldersTree.__new__(FoldersTree)
        paths = [Path("song.mp3"), Path("song.flac")]
        assert tree.filter_paths(paths) == paths
    def test_excludes_non_audio_files(self):
        tree = FoldersTree.__new__(FoldersTree)
        paths = [Path("readme.txt"), Path("cover.jpg"), Path("playlist.m3u")]
        assert tree.filter_paths(paths) == []
    def test_wav_and_aac_are_excluded_despite_being_supported_by_the_database(self):
        # Real discrepancy: Database.SONG_EXTENSIONS (see
        # tests/integration/test_database.py) includes "wav" and "aac" --
        # files with those extensions can be imported into the library --
        # but FoldersTree.filter_paths only allows "", ".mp3", ".flac".
        # A .wav or .aac file that's a perfectly valid, already-imported
        # library song is invisible when browsing the Folders tab.
        tree = FoldersTree.__new__(FoldersTree)
        paths = [Path("song.wav"), Path("song.aac"), Path("song.mp3")]
        assert tree.filter_paths(paths) == [Path("song.mp3")]


class TestFileDetailsInitialState:
    async def test_all_fields_start_blank(self, make_harness_app, fake_db, real_cf):
        app = make_harness_app(FileDetails(), db=fake_db, cf=real_cf, include_playback_info=False)
        async with app.run_test() as pilot:
            details = app.query_one(FileDetails)
            for field_id in ALL_FIELD_IDS:
                assert details.query_one(f"#{field_id}").content == ""


class TestFileDetailsPopulate:
    async def test_populates_every_field(self, make_harness_app, fake_db, real_cf, tmp_path):
        f = tmp_path / "song.mp3"
        f.write_bytes(b"fake audio data")
        app = make_harness_app(FileDetails(), db=fake_db, cf=real_cf, include_playback_info=False)
        async with app.run_test() as pilot:
            details = app.query_one(FileDetails)
            details.populate(f)

            st = f.stat()
            created = getattr(st, "st_birthtime", st.st_ctime)
            assert details.query_one("#filename").content == "song.mp3"
            assert details.query_one("#date_modified").content == f"Date modified: {datetime.fromtimestamp(st.st_mtime).strftime(FMT)}"
            assert details.query_one("#date_created").content == f"Date created: {datetime.fromtimestamp(created).strftime(FMT)}"
            assert details.query_one("#date_added").content == "Date added: "
            assert details.query_one("#filepath").content == "File path: "
    async def test_falls_back_to_ctime_without_birthtime(self, make_harness_app, fake_db, real_cf):
        # Linux's os.stat_result has no st_birthtime; this used to crash populate().
        st = SimpleNamespace(st_mtime=0, st_ctime=86400 * 365)
        fake_path = SimpleNamespace(name="song.mp3", stat=lambda: st)
        app = make_harness_app(FileDetails(), db=fake_db, cf=real_cf, include_playback_info=False)
        async with app.run_test() as pilot:
            details = app.query_one(FileDetails)
            details.populate(fake_path)
            assert details.query_one("#date_created").content == f"Date created: {datetime.fromtimestamp(st.st_ctime).strftime(FMT)}"


class TestFoldersPageSelection:
    async def test_selecting_a_file_shows_details(self, make_harness_app, fake_db, real_cf, tmp_path):
        (tmp_path / "song.mp3").write_bytes(b"data")
        real_cf.library_path = str(tmp_path)
        app = make_harness_app(FoldersPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            page = app.query_one(FoldersPage)
            assert page.has_class("details") is False

            tree = page.query_one(FoldersTree)
            event = DirectoryTree.FileSelected(tree.cursor_node, tmp_path / "song.mp3")
            page.on_directory_tree_file_selected(event)

            assert page.has_class("details") is True
            assert page.query_one(FileDetails).query_one("#filename").content == "song.mp3"
    async def test_missing_library_folder_mounts_without_details(self, make_harness_app, fake_db, real_cf, tmp_path):
        # DirectoryTree reports a missing root as a selected file; populate() used to stat it and crash.
        real_cf.library_path = str(tmp_path / "Music")
        app = make_harness_app(FoldersPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.query_one(FoldersPage).has_class("details") is False
    async def test_action_return_removes_details_class(self, make_harness_app, fake_db, real_cf, tmp_path):
        real_cf.library_path = str(tmp_path)
        app = make_harness_app(FoldersPage(), db=fake_db, cf=real_cf)
        async with app.run_test() as pilot:
            page = app.query_one(FoldersPage)
            page.add_class("details")
            assert page.has_class("details") is True
            page.action_return()
            assert page.has_class("details") is False
