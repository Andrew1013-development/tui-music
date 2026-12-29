import dataclasses
import time

import pytest

from app.core.online.presence import RichPresence


class FakePresence:
    """Records what would reach Discord. Each instance is the one RichPresence's thread creates."""
    def __init__(self, client_id):
        self.calls = []
        self.closed = False
    def connect(self):
        pass
    def update(self, **kwargs):
        self.calls.append(("update", kwargs))
    def clear(self):
        self.calls.append(("clear", {}))
    def close(self):
        self.closed = True


@pytest.fixture
def make_rp():
    made = []
    def _make(min_interval=0.0):
        fakes = []
        rp = RichPresence("id", presence_factory=lambda cid: fakes.append(FakePresence(cid)) or fakes[-1], min_interval=min_interval)
        made.append(rp)
        wait_until(lambda: fakes)
        return rp, fakes[0]
    yield _make
    for rp in made:
        rp.shutdown()


def wait_until(condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def settle(fake, seconds=0.3):
    """Wait until nothing new has been sent for a moment."""
    count = -1
    while count != len(fake.calls):
        count = len(fake.calls)
        time.sleep(seconds)


def test_a_burst_of_changes_sends_the_first_then_only_the_latest(make_rp, sample_song):
    rp, fake = make_rp(min_interval=0.5)
    songs = [dataclasses.replace(sample_song, title=f"song {i}") for i in range(100)]
    for song in songs:
        rp.update(song)
    wait_until(lambda: len(fake.calls) == 2)
    settle(fake, 0.7)
    assert [kwargs["details"] for _, kwargs in fake.calls] == ["song 0", "song 99"]


def test_playing_sends_timestamps_from_the_current_position(make_rp, sample_song):
    rp, fake = make_rp()
    before = time.time()
    rp.update(sample_song, progress=5.0)
    wait_until(lambda: fake.calls)
    kwargs = fake.calls[0][1]
    assert before - 5 - 1 <= kwargs["start"] <= time.time() - 5
    assert kwargs["end"] - kwargs["start"] == sample_song.duration  # whole seconds, and the duration is 15.0
    assert (kwargs["details"], kwargs["state"]) == ("test title", "test artist")


def test_pause_drops_the_timestamps_and_resume_restores_them(make_rp, sample_song):
    rp, fake = make_rp()
    rp.update(sample_song)
    wait_until(lambda: len(fake.calls) == 1)
    rp.pause(4.0)
    wait_until(lambda: len(fake.calls) == 2)
    paused = fake.calls[1][1]
    assert "start" not in paused and "end" not in paused
    assert paused["state"] == "test artist (paused)"
    rp.resume(4.0)
    wait_until(lambda: len(fake.calls) == 3)
    resumed = fake.calls[2][1]
    assert resumed["state"] == "test artist"
    assert resumed["start"] <= time.time() - 4


def test_seek_moves_the_bar_and_keeps_a_pause(make_rp, sample_song):
    rp, fake = make_rp()
    rp.update(sample_song)
    rp.pause(1.0)
    rp.seek(10.0)
    wait_until(lambda: fake.calls and fake.calls[-1][1]["state"].endswith("(paused)"))
    settle(fake)
    assert "start" not in fake.calls[-1][1]


def test_unknown_length_sends_no_end(make_rp, sample_song):
    rp, fake = make_rp()
    rp.update(dataclasses.replace(sample_song, duration=0.0))
    wait_until(lambda: fake.calls)
    assert "start" in fake.calls[0][1] and "end" not in fake.calls[0][1]


def test_stop_clears_and_changes_without_a_song_send_nothing(make_rp, sample_song):
    rp, fake = make_rp()
    rp.pause(1.0)
    rp.resume(1.0)
    rp.seek(1.0)
    rp.update(sample_song)
    rp.stop()
    rp.seek(5.0)  # nothing is playing any more
    wait_until(lambda: fake.calls and fake.calls[-1][0] == "clear")
    settle(fake)
    assert [name for name, _ in fake.calls] in (["clear"], ["update", "clear"])


def test_shutdown_closes_the_connection(make_rp):
    rp, fake = make_rp()
    rp.shutdown()
    assert fake.closed
