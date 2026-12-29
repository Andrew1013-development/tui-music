import pytest
from hypothesis import given, strategies as st

from app.core.tracker import Completed, PlayCounted, PlayTracker

PLAY, DONE = PlayCounted(1), Completed(1)


class Player:
    """A simulated audio player that ticks the tracker, 4 times per second by default."""
    def __init__(self, duration, known=True, loop=False):
        self.duration, self.loop = duration, loop
        self.now, self.position, self.playing, self.active = 100.0, 0.0, True, True
        self.passes, self.listened = 1, 0.0
        self.events = []
        self.tracker = PlayTracker()
        self.tracker.start(1, duration if known else 0.0)
        self.tick()
    def tick(self):
        new = self.tracker.tick(self.now, self.position, self.playing, self.active)
        self.events += new
        return new
    def run(self, seconds, step=0.25):
        for _ in range(round(seconds / step)):
            self.now += step
            if self.playing:
                self.position += step
                self.listened += step
                if self.position >= self.duration:
                    if self.loop:
                        self.position -= self.duration
                        self.passes += 1
                    else:
                        self.position, self.playing, self.active = 0.0, False, False
            self.tick()
        return self.events
    def seek(self, delta):
        if self.active:
            self.position = min(max(self.position + delta, 0.0), self.duration)
            self.tracker.seeked(self.position)
    def toggle(self):
        if self.active:
            self.playing = not self.playing


@pytest.mark.parametrize("duration, threshold", [(31, 15.5), (200, 100), (1000, 240)])
def test_long_track_counts_at_half_or_four_minutes(duration, threshold):
    player = Player(duration)
    assert player.run(threshold - 0.25) == []
    assert player.run(0.25) == [PLAY]
    assert player.run(duration) == [PLAY, DONE]


@pytest.mark.parametrize("duration", [5, 30])
def test_short_track_counts_when_it_finishes(duration):
    player = Player(duration)
    assert player.run(duration - 0.25) == []
    assert player.run(1) == [PLAY, DONE]


def test_unknown_length_counts_after_30_seconds():
    player = Player(60, known=False)
    assert player.run(29.75) == []
    assert player.run(0.25) == [PLAY]
    assert player.run(40) == [PLAY, DONE]


def test_pause_adds_nothing_and_is_not_an_end():
    player = Player(100)
    player.run(40)
    player.toggle()
    assert player.run(500) == []
    player.toggle()
    assert player.run(9) == []
    assert player.run(2) == [PLAY]


def test_seeking_to_the_end_completes_without_a_play():
    player = Player(100)
    player.run(10)
    player.seek(200)
    assert player.run(1) == [DONE]


def test_seeking_back_is_not_a_loop():
    player = Player(100)
    player.run(20)
    player.seek(-15)
    assert player.run(20) == []


def test_every_loop_pass_counts():
    player = Player(100, loop=True)
    assert player.run(310) == [PLAY, DONE] * 3


def test_seeking_past_the_end_with_loop_on_completes_the_pass():
    player = Player(100, loop=True)
    player.run(10)
    player.seek(200)
    assert player.run(1) == [DONE]


def test_stop_and_switching_songs_do_not_complete():
    player = Player(100)
    player.run(40)
    player.tracker.start(2, 100.0)
    assert player.run(20) == []  # the first song's 40 s don't carry over
    player.tracker.stop()
    assert player.run(100) == []


@given(
    duration=st.integers(min_value=1, max_value=600),
    known=st.booleans(),
    loop=st.booleans(),
    actions=st.lists(st.one_of(
        st.tuples(st.just("run"), st.integers(min_value=1, max_value=120)),
        st.tuples(st.just("seek"), st.integers(min_value=-300, max_value=300)),
        st.tuples(st.just("toggle"), st.none()),
    ), max_size=25),
)
def test_counts_never_exceed_passes_or_come_early(duration, known, loop, actions):
    player = Player(duration, known, loop)
    for name, value in actions:
        getattr(player, name)(*([] if value is None else [value]))
    plays, completions = player.events.count(PLAY), player.events.count(DONE)
    assert plays <= player.passes
    assert completions == player.passes - 1 + (not player.active)
    if not known or duration > 30:
        threshold = min(duration / 2, 240) if known else 30
        assert plays * threshold <= player.listened
    else:
        assert plays == completions
