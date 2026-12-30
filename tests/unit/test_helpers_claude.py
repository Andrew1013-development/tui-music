import gc
import weakref

import pytest
from app.core.helpers import format_time, format_time_full, format_storage_size, freeze_long_lived, hash_string_to_color

class TestFormatTime:
    @pytest.mark.parametrize(
        "seconds, expected",
        [
            (0, "0:00"),
            (59, "0:59"),
            (60, "1:00"),
            (600, "10:00"),
            (601, "10:01"),
            (3600, "1:00:00"),
        ]
    )
    def test_correct_format(self, seconds, expected):
        assert format_time(seconds) == expected
    def test_force_hour(self):
        assert format_time(60, h=True) == "0:01:00"

class TestFormatTimeFull:
    @pytest.mark.parametrize(
        "seconds, expected",
        [
            (0, "0 seconds"),
            (1, "1 second"),
            (59, "59 seconds"),
            (60, "1 minute"),
            (61, "1 minute 1 second"),
            (119, "1 minute 59 seconds"),
            (120, "2 minutes"),
            (121, "2 minutes 1 second"),
            (179, "2 minutes 59 seconds"),
            (600, "10 minutes"),
            (601, "10 minutes 1 second"),
            (659, "10 minutes 59 seconds"),
            (3600, "1 hour"),
            (3601, "1 hour 1 second"),
            (3659, "1 hour 59 seconds"),
            (3660, "1 hour 1 minute"),
            (3661, "1 hour 1 minute 1 second"),
            (3719, "1 hour 1 minute 59 seconds"),
            (7140, "1 hour 59 minutes"),
            (7141, "1 hour 59 minutes 1 second"),
            (7199, "1 hour 59 minutes 59 seconds"),
            (7200, "2 hours"),
            (7201, "2 hours 1 second"),
            (7259, "2 hours 59 seconds"),
            (7260, "2 hours 1 minute"),
            (7261, "2 hours 1 minute 1 second"),
            (7319, "2 hours 1 minute 59 seconds"),
            (10740, "2 hours 59 minutes"),
            (10741, "2 hours 59 minutes 1 second"),
            (10799, "2 hours 59 minutes 59 seconds"),
        ]
    )
    def test_correct_format(self, seconds, expected):
        assert format_time_full(seconds) == expected

class TestFormatStorageSize:
    @pytest.mark.parametrize(
        "raw_size, expected",
        [
            (0, "0 bytes"),
            (1, "1 bytes"),
            (500, "500 bytes"),
            (999, "999 bytes"),
            (1000, "1.0KB"),
            (1500, "1.5KB"),
            (999_999, "1000.0KB"),  # rounds up to the next whole KB right at the MB boundary
            (10**6, "1.0MB"),
            (1_500_000, "1.5MB"),
            (10**9, "1.0GB"),
            (2_500_000_000, "2.5GB"),
        ]
    )
    def test_correct_format(self, raw_size, expected):
        assert format_storage_size(raw_size) == expected
    def test_boundary_is_inclusive_going_up_a_unit(self):
        # exactly at a threshold should already report in the *next* unit,
        # not linger in the smaller one (guards off-by-one on the >= checks)
        assert format_storage_size(10**3).endswith("KB")
        assert format_storage_size(10**3 - 1).endswith("bytes")
        assert format_storage_size(10**6).endswith("MB")
        assert format_storage_size(10**6 - 1).endswith("KB")
        assert format_storage_size(10**9).endswith("GB")
        assert format_storage_size(10**9 - 1).endswith("MB")

class TestHashStringToColor:
    def test_deterministic(self):
        assert hash_string_to_color("Project Wingman") == hash_string_to_color("Project Wingman")
    def test_format(self):
        res = hash_string_to_color("this is a test album string")
        assert res.startswith("#") and len(res) == 7
    def test_hex_digits_only(self):
        res = hash_string_to_color("Aurras")
        assert all(c in "0123456789abcdef" for c in res[1:])
    def test_known_regression_value(self):
        # locks the hashing algorithm (sha1 -> first 6 hex chars) against
        # accidental changes, e.g. swapping sha1 for another hash function
        assert hash_string_to_color("test") == "#a94a8f"
    def test_empty_string_does_not_raise(self):
        res = hash_string_to_color("")
        assert res.startswith("#") and len(res) == 7


class _Node:
    """Refers to itself, so only the cyclic garbage collector can free it."""
    def __init__(self):
        self.me = self


class TestFreezeLongLived:
    def test_frees_garbage_first_then_freezes_what_is_alive(self):
        alive, dead = _Node(), _Node()
        gone = weakref.ref(dead)
        del dead
        try:
            freeze_long_lived()
            assert gone() is None  # collected, not frozen with the rest
            assert gc.get_freeze_count() > 0
        finally:
            gc.unfreeze()
    def test_without_a_thaw_only_what_was_made_since_the_last_call_is_collected(self):
        # a walk of the new objects alone: about 25 ms after the albums grid is built, against 70-100 ms for every object
        frozen_then_dropped = _Node()
        earlier = weakref.ref(frozen_then_dropped)
        try:
            freeze_long_lived()
            del frozen_then_dropped
            alive, dead = _Node(), _Node()
            gone = weakref.ref(dead)
            del dead
            freeze_long_lived(thaw=False)
            assert gone() is None  # made since, so collected
            assert earlier() is not None  # frozen before, so left for the next full call
            assert gc.get_freeze_count() > 0
            freeze_long_lived()
            assert earlier() is None
        finally:
            gc.unfreeze()
    def test_the_next_call_frees_what_the_last_one_froze(self):
        node = _Node()
        gone = weakref.ref(node)
        try:
            freeze_long_lived()
            del node
            gc.collect()
            assert gone() is not None  # frozen: an ordinary collection no longer sees it
            freeze_long_lived()
            assert gone() is None
        finally:
            gc.unfreeze()
