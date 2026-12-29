import pytest
from hypothesis import given, strategies as st

from app.core.tracker import SAVE_EVERY, Completed, Listened, PlayCounted, PlayTracker

PLAY, DONE = PlayCounted(1), Completed(1)


class Player:
    """A simulated audio player that ticks the tracker, 4 times per second by default."""
    def __init__(self, duration, known=True, loop=False):
        self.duration, self.loop = duration, loop
        self.now, self.position, self.playing, self.active = 100.0, 0.0, True, True
        self.passes, self.listened, self.toggles = 1, 0.0, 0
        self.events = []  # plays and completions
        self.saved = []  # Listened events, kept apart so the counting tests stay exact
        self.tracker = PlayTracker()
        self.tracker.start(1, duration if known else 0.0)
        self.tick()
    def tick(self):
        new = self.tracker.tick(self.now, self.position, self.playing, self.active)
        self.saved += [e for e in new if isinstance(e, Listened)]
        new = [e for e in new if not isinstance(e, Listened)]
        self.events += new
        return new
    def flush(self):
        self.saved += self.tracker.flush()
    def saved_seconds(self, song_id=1):
        return sum(e.seconds for e in self.saved if e.song_id == song_id)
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
            self.toggles += 1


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


def test_listening_is_saved_every_30_seconds():
    player = Player(1000)
    player.run(SAVE_EVERY - 0.25)
    assert player.saved == []
    player.run(0.25)
    assert player.saved == [Listened(1, SAVE_EVERY)]
    player.run(SAVE_EVERY)
    assert player.saved_seconds() == 2 * SAVE_EVERY


def test_listening_is_saved_when_a_pass_ends():
    player = Player(100)
    player.run(101)
    assert player.saved_seconds() == pytest.approx(100, abs=0.25)  # the last tick sees the song stopped
    player.flush()
    assert player.saved_seconds() == pytest.approx(100, abs=0.25)  # nothing left over


def test_pausing_and_seeking_add_no_listening_time():
    player = Player(1000)
    player.run(10)
    player.toggle()
    player.run(500)
    player.toggle()
    player.seek(300)
    player.run(10)
    player.flush()
    assert player.saved_seconds() == pytest.approx(20, abs=0.25)


def test_switching_songs_keeps_flushed_time_and_stop_drops_it():
    player = Player(1000)
    player.run(10)
    player.flush()  # what SongTable.play_song does before the next song starts
    player.tracker.start(2, 1000.0)
    player.run(5)
    player.tracker.stop()  # a purge: song ids are about to change
    player.flush()
    assert player.saved == [Listened(1, 10.0)]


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
    player.flush()
    saved = player.saved_seconds()
    assert all(0 < e.seconds <= SAVE_EVERY for e in player.saved)
    # each resume and each end can miss one tick of listening, never add to it
    assert player.listened - 0.25 * (player.toggles + 1) - 1e-9 <= saved <= player.listened + 1e-9
    plays, completions = player.events.count(PLAY), player.events.count(DONE)
    assert plays <= player.passes
    assert completions == player.passes - 1 + (not player.active)
    if not known or duration > 30:
        threshold = min(duration / 2, 240) if known else 30
        assert plays * threshold <= player.listened
    else:
        assert plays == completions
