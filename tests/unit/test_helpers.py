import pytest
from app.core.helpers import format_time, format_time_full, format_storage_size, hash_string_to_color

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
    pass

class TestHashStringToColor:
    def test_deterministic(self):
        assert hash_string_to_color("Project Wingman") == hash_string_to_color("Project Wingman")
    def test_format(self):
        res = hash_string_to_color("this is a test album string")
        assert res.startswith("#") and len(res) == 7