from os import sep

from unittest.mock import patch, MagicMock

from mutagen.id3 import TIT2, TPE1, TALB, TPE2, TRCK, TDRC
from mutagen.mp3 import HeaderNotFoundError
from mutagen.flac import FLACNoHeaderError
from mutagen.id3._util import ID3NoHeaderError

from app.core.models import Song
from app.core.helpers import process_frame, process_frame_2


# ---------------------------------------------------------------------------
# process_frame / process_frame_2 -- pure logic, exercised directly with
# real mutagen frame objects (no audio files or mocking needed at all).
# These belong conceptually with Phase 1's pure-function tests; they were
# missed there because helpers.py was mis-copied during that phase's
# scratch validation. Included here since Song.from_file depends on them.
# ---------------------------------------------------------------------------
class TestProcessFrame:
    def test_text_frame_returns_first_value_as_str(self):
        frame = TIT2(encoding=3, text=["My Title"])
        assert process_frame(frame) == "My Title"
    def test_numeric_part_frame_returns_leading_int(self):
        frame = TRCK(encoding=3, text=["5/12"])
        assert process_frame(frame) == 5
    def test_numeric_part_frame_without_total_returns_int(self):
        frame = TRCK(encoding=3, text=["7"])
        assert process_frame(frame) == 7
    def test_timestamp_frame_returns_year_as_int(self):
        frame = TDRC(encoding=3, text=["2019-05-01"])
        assert process_frame(frame) == 2019
    def test_non_frame_value_passes_through_unchanged(self):
        # this is the fallback path used when a tag is absent, e.g.
        # metadata.get("TIT2", file) where file is a plain str
        assert process_frame("some_file.mp3") == "some_file.mp3"
        assert process_frame(0) == 0
        assert process_frame(None) is None

class TestProcessFrame2:
    def test_list_returns_first_element(self):
        assert process_frame_2(["Flac Title"]) == "Flac Title"
    def test_string_passes_through_unchanged(self):
        assert process_frame_2("already a string") == "already a string"
    def test_other_value_passes_through_unchanged(self):
        assert process_frame_2(0) == 0
        assert process_frame_2(None) is None


def _make_mutagen_mock(tags, length=180.0):
    mock_obj = MagicMock()
    mock_obj.info.length = length
    mock_obj.tags = tags
    return mock_obj


class TestSongFromFileMP3:
    def test_full_id3_metadata_is_parsed(self):
        tags = {
            "TIT2": TIT2(encoding=3, text=["My Title"]),
            "TPE1": TPE1(encoding=3, text=["My Artist"]),
            "TALB": TALB(encoding=3, text=["My Album"]),
            "TPE2": TPE2(encoding=3, text=["Album Artist"]),
            "TRCK": TRCK(encoding=3, text=["3/10"]),
            "TDRC": TDRC(encoding=3, text=["2021-06-01"]),
        }
        with patch("app.core.models.MP3", return_value=_make_mutagen_mock(tags, 200.5)):
            song = Song.from_file("track.mp3", "/music")

        assert song.title == "My Title"
        assert song.artist == "My Artist"
        assert song.album == "My Album"
        assert song.album_artist == "Album Artist"
        assert song.track_number == 3
        assert isinstance(song.track_number, int)
        assert song.year == 2021
        assert song.duration == 200.5
        assert song.filepath == f"/music{sep}track.mp3"
        assert song.plays == 0
        assert song.completions == 0
    def test_missing_tags_object_falls_back_to_filename(self):
        # f.tags is None for a file with no ID3 tags block at all
        with patch("app.core.models.MP3", return_value=_make_mutagen_mock(tags=None, length=42.0)):
            song = Song.from_file("untagged.mp3", "/music")

        assert song.title == "untagged.mp3"
        assert song.artist == ""
        assert song.album == ""
        assert song.album_artist == ""
        assert song.track_number == 0
        assert song.year is None
        assert song.duration == 42.0
    def test_partial_tags_fall_back_per_field(self):
        # only a title tag present; everything else should use the
        # per-field defaults baked into the metadata.get(..., default) calls
        tags = {"TIT2": TIT2(encoding=3, text=["Only Title"])}
        with patch("app.core.models.MP3", return_value=_make_mutagen_mock(tags, 10.0)):
            song = Song.from_file("partial.mp3", "/music")

        assert song.title == "Only Title"
        assert song.artist == ""
        assert song.track_number == 0
        assert song.year is None
    def test_id3_no_header_error_falls_back_to_defaults(self):
        with patch("app.core.models.MP3", side_effect=ID3NoHeaderError):
            song = Song.from_file("broken.mp3", "/music")

        assert song.title == "broken.mp3"
        assert song.duration == 0.0
        assert song.filepath == f"/music{sep}broken.mp3"
    def test_mpeg_header_not_found_falls_back_to_defaults(self):
        with patch("app.core.models.MP3", side_effect=HeaderNotFoundError):
            song = Song.from_file("corrupt.mp3", "/music")

        assert song.title == "corrupt.mp3"
        assert song.duration == 0.0

class TestSongFromFileFLAC:
    def test_full_vorbis_metadata_is_parsed(self):
        tags = {
            "TITLE": ["Flac Title"],
            "ARTIST": ["Flac Artist"],
            "ALBUM": ["Flac Album"],
            "ALBUMARTIST": ["Flac Album Artist"],
            "TRACKNUMBER": ["7"],
            "DATE": ["2018"],
        }
        with patch("app.core.models.FLAC", return_value=_make_mutagen_mock(tags, 321.0)):
            song = Song.from_file("track.flac", "/music")

        assert song.title == "Flac Title"
        assert song.artist == "Flac Artist"
        assert song.album == "Flac Album"
        assert song.album_artist == "Flac Album Artist"
        assert song.year == 2018
        assert song.duration == 321.0
    def test_missing_tags_object_falls_back_to_filename(self):
        with patch("app.core.models.FLAC", return_value=_make_mutagen_mock(tags=None, length=10.0)):
            song = Song.from_file("untagged.flac", "/music")

        assert song.title == "untagged.flac"
        assert song.track_number == 0
        assert song.year is None
    def test_flac_no_header_error_falls_back_to_defaults(self):
        with patch("app.core.models.FLAC", side_effect=FLACNoHeaderError):
            song = Song.from_file("broken.flac", "/music")

        assert song.title == "broken.flac"
        assert song.duration == 0.0
    def test_track_number_type_is_inconsistent_with_mp3(self):
        # Documents a real behaviour gap rather than asserting it's fine:
        # MP3's TRCK goes through process_frame(), whose NumericPartTextFrame
        # branch does `+frame` and yields an int (see
        # TestSongFromFileMP3.test_full_id3_metadata_is_parsed, where
        # track_number == 3 as an int). FLAC's TRACKNUMBER goes through
        # process_frame_2() instead, whose list branch just returns
        # frame[0] with no int() cast -- so it stays a str. Any code that
        # assumes track_number is always an int (sorting, the `duration`/
        # `track_number INTEGER` SQLite column, format strings) will behave
        # differently depending on whether the source file was MP3 or FLAC.
        tags = {"TITLE": ["T"], "TRACKNUMBER": ["7"]}
        with patch("app.core.models.FLAC", return_value=_make_mutagen_mock(tags, 1.0)):
            song = Song.from_file("track.flac", "/music")

        assert song.track_number == "7"
        assert isinstance(song.track_number, str)
    def test_full_iso_date_tag_reads_year(self):
        # FLAC taggers often write a full ISO date into DATE, not a bare year.
        tags = {"TITLE": ["T"], "DATE": ["2018-01-01"]}
        with patch("app.core.models.FLAC", return_value=_make_mutagen_mock(tags, 1.0)):
            assert Song.from_file("track.flac", "/music").year == 2018
