import dataclasses
from os.path import join

import pytest

from app.core.models import Song
from app.core.scrobble import Scrobble, Verdict, eligible, keep_ignored, request_params, retry_wait, to_scrobble, verdict

SONG = Song(
    title="Karma Police", artist="Radiohead", album="OK Computer", album_artist="Radiohead", track_number=6,
    plays=0, completions=0, duration=261.7,
    filepath=join("music", "06 karma.mp3"),  # with the platform's separator, as Song.from_file builds it
)


def song(**changes) -> Song:
    return dataclasses.replace(SONG, **changes)


@pytest.mark.parametrize("changes, expected", [
    ({}, True),
    ({"artist": ""}, False),
    ({"artist": "  "}, False),
    ({"artist": None}, False),  # the column allows it
    ({"title": "06 karma.mp3"}, False),  # the file name fallback
    ({"title": " x.mp3", "filepath": join("music", " x.mp3")}, False),  # the same, for a name that starts with a space
    ({"title": "06 karma"}, True),  # a tag that only looks like the file name
    ({"title": ""}, False),
    ({"title": "  "}, False),
    ({"duration": 30.0}, False),
    ({"duration": 30.1}, True),
    ({"duration": 0.0}, False),  # unknown, e.g. WAV files
])
def test_eligible(changes, expected):
    assert eligible(song(**changes)) is expected


def test_every_field_of_a_well_tagged_song():
    assert to_scrobble(song(album_artist="Various Artists"), 1700000000.0) == Scrobble(
        artist="Radiohead", title="Karma Police", started_at=1700000000, album="OK Computer",
        album_artist="Various Artists", track_number=6, duration=261,
    )


@pytest.mark.parametrize("raw, sent", [
    (3, 3), ("3/12", 3), (" 3/12", 3), ("07", 7), (0, None), ("0/12", None), ("A1", None), (None, None), ("", None),
    (-1, None), ("-1/12", None),
    (999999999, 999999999),
    # corrupt tags: an SQLite column can't hold the first, and int() refuses the second
    ("99999999999999999999/1", None), ("9" * 5000 + "/1", None), (9999999999, None),
    (1e20, None), (1.2345678901234567e19, None),  # what SQLite makes of a tag of 20 digits
    (1.05, None),
])
def test_track_number(raw, sent):
    assert to_scrobble(song(track_number=raw), 0).track_number == sent


@pytest.mark.parametrize("artist, album_artist, sent", [
    ("Radiohead", "Radiohead", ""),
    ("Tyler, The Creator", "Tyler, The Creator", ""),
    ("Tyler, The Creator", "Tyler", ""),  # the importer's guess, not a tag
    (" Tyler , The Creator", "Tyler", ""),  # import strips its guess, but not the artist
    ("Tyler, The Creator", "The Creator", "The Creator"),
    ("Thom Yorke", "Various Artists", "Various Artists"),
    # near matches are real tags: only a comma ends the importer's guess
    ("Eminem feat. Rihanna", "Eminem", "Eminem"),
    ("Radiohead & X", "Radiohead", "Radiohead"),
    ("radiohead", "Radiohead", "Radiohead"),
    ("Radiohead", None, ""),
    ("Radiohead", "  ", ""),
])
def test_album_artist(artist, album_artist, sent):
    assert to_scrobble(song(artist=artist, album_artist=album_artist), 0).album_artist == sent


def test_times_are_whole_seconds():
    s = to_scrobble(song(), 1700000000.9)
    assert (s.started_at, s.duration) == (1700000000, 261)


def test_an_unknown_length_is_left_out():
    assert to_scrobble(song(duration=0.0), 0).duration is None


def test_padding_is_stripped_and_a_blank_album_left_out():
    s = to_scrobble(song(artist=" Radiohead ", title="\tKarma Police ", album="  "), 0)
    assert (s.artist, s.title, s.album) == ("Radiohead", "Karma Police", "")


def test_text_outside_latin_script_is_unchanged():
    s = to_scrobble(song(title="Trễ giờ cơm", artist="黒い涙", album="黒い涙", album_artist="Trễ giờ cơm"), 0)
    assert (s.title, s.artist, s.album, s.album_artist) == ("Trễ giờ cơm", "黒い涙", "黒い涙", "Trễ giờ cơm")


def test_request_params_index_each_play_and_leave_out_unknown_fields():
    assert request_params([Scrobble("A", "T", 5), Scrobble("B", "U", 6, "Al", "AA", 2, 90)]) == {
        "artist[0]": "A", "track[0]": "T", "timestamp[0]": 5,
        "artist[1]": "B", "track[1]": "U", "timestamp[1]": 6,
        "album[1]": "Al", "albumArtist[1]": "AA", "trackNumber[1]": 2, "duration[1]": 90,
    }


CODES = range(1000)  # last.fm's own and every HTTP status
RETRY = [8, 11, 16, 29, 500, 502, 503, 504]
SIGN_IN = [4, 9, 14, 15, 17]
KEY_REFUSED = [10, 13, 26]


@pytest.mark.parametrize("expected, codes", [
    (Verdict.RETRY, RETRY),
    (Verdict.SIGN_IN, SIGN_IN),
    (Verdict.KEY_REFUSED, KEY_REFUSED),
    (Verdict.UNKNOWN, [c for c in CODES if c not in RETRY + SIGN_IN + KEY_REFUSED]),
])
def test_verdicts(expected, codes):
    assert [c for c in CODES if verdict(c) is expected] == codes


def test_only_the_daily_limit_keeps_an_ignored_play():
    assert [c for c in CODES if keep_ignored(c)] == [5]


def test_retry_wait_doubles_to_half_an_hour():
    assert [retry_wait(n) for n in range(1, 8)] == [60, 120, 240, 480, 960, 1800, 1800]


def test_retry_wait_survives_weeks_offline():
    assert retry_wait(2000) == 1800  # 2 ** 1999 doesn't fit in a float
