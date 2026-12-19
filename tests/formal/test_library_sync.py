"""Library sync property for Database.import_library and Database.update_library.

Property: after update_library(lib), the songs table holds exactly one row per
supported audio file under lib (a file whose extension, case-insensitive, is in
Database.SONG_EXTENSIONS), and every song whose file stayed on disk keeps its id,
its play count and its playlist entries.

Hypothesis drives the real Database against a real temp folder and SQLite file
through random sequences of: add file, delete file, play song, add song to
playlist, run a library update. The disk is the source of truth; nothing is mocked.
"""
import asyncio
import os
import shutil
import tempfile
from os.path import join, splitext

import pytest
from hypothesis import HealthCheck, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule, run_state_machine_as_test

from app.core.database import Database
from app.core.models import Playlist

SUPPORTED = {"." + e for e in Database.SONG_EXTENSIONS}
SETTINGS = settings(
    max_examples=60,
    stateful_step_count=12,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)

# smallest FLAC mutagen accepts: magic + one STREAMINFO block (44.1 kHz, mono, 16-bit, 1 s)
VALID_FLAC = b"fLaC\x80\x00\x00\x22" + bytes.fromhex(
    "10001000000000000000" "0ac442f00000ac44" "00000000000000000000000000000000"
)

STEMS = st.text(alphabet="abc", min_size=1, max_size=2)
LOWER_EXTS = [".mp3", ".flac", ".wav", ".aac", ".jpg", ".txt"]


def names(exts, dotted=False):
    stem = st.builds(lambda a, b: f"{a}.{b}", STEMS, STEMS) if dotted else STEMS
    return st.builds(lambda s, e: s + e, stem, st.sampled_from(exts))


def write_audio(path):
    """Empty files, except a valid header for FLAC: an empty .flac crashes import (see test_import_survives_corrupt_flac)."""
    with open(path, "wb") as f:
        if path.endswith(".flac"):
            f.write(VALID_FLAC)


def disk_songs(lib):
    return {
        join(root, f)
        for root, _, files in os.walk(lib)
        for f in files
        if splitext(f)[1].lower() in SUPPORTED
    }


class LibrarySync(RuleBasedStateMachine):
    NAMES = names(LOWER_EXTS)

    def __init__(self):
        super().__init__()
        self.tmp = tempfile.mkdtemp(prefix="tuimusic-formal-")
        self.lib = join(self.tmp, "library")
        os.makedirs(join(self.lib, "sub"))
        shutil.copy("schema.sql", join(self.tmp, "schema.sql"))
        self.db = Database(join(self.tmp, "database.db"), join(self.tmp, "schema.sql"))
        self.playlist_id = self.db.add_playlist(Playlist(name="verify", description="", created=0))
        self.plays = {}         # filepath -> plays we set through update_song
        self.in_playlist = set()  # filepaths we added to the playlist

    def teardown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _file(self, name, sub):
        return join(self.lib, "sub", name) if sub else join(self.lib, name)

    def _db_songs(self):
        return {s.filepath: s for s in self.db.get_all_songs()}

    @initialize(data=st.data())
    def import_initial(self, data):
        for name, sub in data.draw(st.lists(st.tuples(self.NAMES, st.booleans()), max_size=5)):
            write_audio(self._file(name, sub))
        asyncio.run(self.db.import_library(self.lib))
        self.check_matches_disk("import_library")

    @rule(data=st.data(), sub=st.booleans())
    def add_file(self, data, sub):
        write_audio(self._file(data.draw(self.NAMES), sub))

    @rule(data=st.data())
    def delete_file(self, data):
        files = sorted(join(r, f) for r, _, fs in os.walk(self.lib) for f in fs)
        if files:
            os.remove(data.draw(st.sampled_from(files)))

    @rule(data=st.data())
    def play_song(self, data):
        songs = sorted(self._db_songs().values(), key=lambda s: s.filepath)
        if songs:
            song = data.draw(st.sampled_from(songs))
            self.db.update_song(song, "plays", song.plays + 1)  # what PlaybackInfo.update_info does
            self.plays[song.filepath] = song.plays + 1

    @rule(data=st.data())
    def add_to_playlist(self, data):
        songs = sorted(self._db_songs().values(), key=lambda s: s.filepath)
        if songs:
            song = data.draw(st.sampled_from(songs))
            self.db.add_song_to_playlist(song.id, self.playlist_id)
            self.in_playlist.add(song.filepath)

    @rule()
    def update_library(self):
        before = {fp: s.id for fp, s in self._db_songs().items()}
        self.db.update_library(self.lib, lambda *a: None)
        self.check_matches_disk("update_library")
        after = self._db_songs()
        on_disk = disk_songs(self.lib)
        for fp, song_id in before.items():
            if fp in on_disk:
                assert after[fp].id == song_id, f"{fp} still on disk but its row was replaced (id {song_id} -> {after[fp].id})"
        self.plays = {fp: n for fp, n in self.plays.items() if fp in on_disk}
        self.in_playlist &= on_disk

    def check_matches_disk(self, after_what):
        in_db, on_disk = set(self._db_songs()), disk_songs(self.lib)
        assert in_db == on_disk, (
            f"after {after_what}: on disk but not in DB: {sorted(on_disk - in_db)}; "
            f"in DB but not on disk: {sorted(in_db - on_disk)}"
        )

    @invariant()
    def user_data_kept(self):
        songs = self._db_songs()
        for fp, n in self.plays.items():
            if fp in songs:
                assert songs[fp].plays == n, f"{fp} play count {n} became {songs[fp].plays}"
        listed = {s.filepath for s in self.db.get_songs_from_playlist(self.playlist_id)}
        for fp in self.in_playlist:
            if fp in songs:
                assert fp in listed, f"{fp} dropped from its playlist"


def machine(name_strategy):
    return type("Machine", (LibrarySync,), {"NAMES": name_strategy})


def test_sync_lowercase_extensions():
    """Guard: one-dot names with lowercase extensions. Passes on the current code."""
    run_state_machine_as_test(machine(names(LOWER_EXTS)), settings=SETTINGS)


# Former findings (2026-12-19), fixed: extension parsing and corrupt-file handling.


def test_sync_mixed_case_extensions():
    """song.MP3 and song.Flac are audio files too."""
    run_state_machine_as_test(machine(names(LOWER_EXTS + [".MP3", ".Flac", ".WAV"])), settings=SETTINGS)


def test_sync_dotted_names():
    """Names like a.b.mp3 ("01. Intro.mp3", "feat. X.flac") are common in real libraries."""
    run_state_machine_as_test(machine(names(LOWER_EXTS, dotted=True)), settings=SETTINGS)


def test_sync_extensionless_files():
    """Libraries hold files with no extension (README, LICENSE, .DS_Store-like names)."""
    run_state_machine_as_test(machine(names(LOWER_EXTS + [""])), settings=SETTINGS)


def test_import_survives_corrupt_flac(tmp_path):
    """A truncated .flac (an interrupted download) must not abort the whole import."""
    lib = tmp_path / "library"
    lib.mkdir()
    (lib / "broken.flac").write_bytes(b"")
    (lib / "fine.wav").write_bytes(b"")
    shutil.copy("schema.sql", tmp_path / "schema.sql")
    db = Database(str(tmp_path / "database.db"), str(tmp_path / "schema.sql"))
    asyncio.run(db.import_library(str(lib)))
    assert {s.filepath for s in db.get_all_songs()} == disk_songs(str(lib))
