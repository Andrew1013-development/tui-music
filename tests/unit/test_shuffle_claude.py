import random
from dataclasses import dataclass

import pytest

from app.core.shuffle import BALANCED, NEVER_REPEAT, TRUE_RANDOM, Shuffler


@dataclass(frozen=True)
class Track:
    id: int
    artist: str


def tracks(*artists: str) -> list[Track]:
    return [Track(i + 1, artist) for i, artist in enumerate(artists)]


def picks(shuffler: Shuffler, songs, algorithm, n) -> list[int]:
    return [shuffler.next(songs, algorithm) for _ in range(n)]


@pytest.mark.parametrize("algorithm", [BALANCED, TRUE_RANDOM, NEVER_REPEAT])
def test_nothing_listed_picks_nothing(algorithm):
    assert Shuffler(random.Random(0)).next([], algorithm) is None


@pytest.mark.parametrize("algorithm", [BALANCED, NEVER_REPEAT])
@pytest.mark.parametrize("seed", range(20))
def test_every_song_plays_once_before_any_repeats(algorithm, seed):
    songs = tracks("A", "A", "B", "C", "C", "C", "D")
    shuffler = Shuffler(random.Random(seed))
    for _ in range(3):  # three whole passes
        assert sorted(picks(shuffler, songs, algorithm, len(songs))) == [s.id for s in songs]


@pytest.mark.parametrize("algorithm", [BALANCED, NEVER_REPEAT])
@pytest.mark.parametrize("seed", range(20))
def test_a_new_pass_does_not_start_with_the_song_that_ended_the_last(algorithm, seed):
    songs = tracks("A", "B", "C")
    shuffler = Shuffler(random.Random(seed))
    order = picks(shuffler, songs, algorithm, 30)
    assert all(a != b for a, b in zip(order, order[1:]))


@pytest.mark.parametrize("algorithm", [BALANCED, NEVER_REPEAT])
def test_a_song_started_another_way_is_not_picked_again_this_pass(algorithm):
    songs = tracks("A", "B", "C", "D")
    shuffler = Shuffler(random.Random(1))
    shuffler.played(3)  # chosen from the list, or restored from the last session
    assert 3 not in picks(shuffler, songs, algorithm, 3)


@pytest.mark.parametrize("seed", range(50))
def test_balanced_alternates_two_artists_with_the_same_number_of_songs(seed):
    songs = tracks(*"AAAAABBBBB")
    by_id = {s.id: s.artist for s in songs}
    order = "".join(by_id[i] for i in picks(Shuffler(random.Random(seed)), songs, BALANCED, 10))
    assert order in ("ABABABABAB", "BABABABABA")


def test_never_repeat_does_not_spread_artists_so_runs_happen():
    songs = tracks(*"AAAAABBBBB")
    by_id = {s.id: s.artist for s in songs}
    runs = 0
    for seed in range(50):
        order = "".join(by_id[i] for i in picks(Shuffler(random.Random(seed)), songs, NEVER_REPEAT, 10))
        runs += "AAA" in order or "BBB" in order
    assert runs > 0  # what Balanced is for


@pytest.mark.parametrize("seed", range(50))
def test_balanced_spaces_an_artist_evenly_through_the_pass(seed):
    songs = tracks(*"AAAAAAAABB")  # B's two songs sit half a pass apart
    order = picks(Shuffler(random.Random(seed)), songs, BALANCED, 10)
    assert abs(order.index(9) - order.index(10)) == 5


def test_true_random_can_repeat_before_every_song_has_played():
    songs = tracks("A", "B", "C", "D")
    order = picks(Shuffler(random.Random(0)), songs, TRUE_RANDOM, 40)
    assert set(order) <= {1, 2, 3, 4}
    assert any(len(set(order[i:i + 4])) < 4 for i in range(0, 40, 4))  # not one pass after another


def test_a_changed_list_is_picked_from_at_once():
    shuffler = Shuffler(random.Random(2))
    songs = tracks("A", "B", "C", "D")
    shuffler.next(songs, NEVER_REPEAT)
    narrowed = songs[:2]  # a search
    assert set(picks(shuffler, narrowed, NEVER_REPEAT, 4)) <= {1, 2}


def test_back_steps_through_what_played():
    songs = tracks("A", "B", "C", "D", "E")
    shuffler = Shuffler(random.Random(3))
    shuffler.played(5)
    first, second = picks(shuffler, songs, NEVER_REPEAT, 2)
    assert shuffler.back() == first
    assert shuffler.back() == 5
    assert shuffler.back() is None  # nothing before the first song
    shuffler.played(5)  # the song back() returned starts: no extra step
    assert shuffler.back() is None


def test_after_going_back_next_moves_on_instead_of_replaying():
    songs = tracks("A", "B", "C", "D", "E")
    shuffler = Shuffler(random.Random(4))
    shuffler.played(1)
    order = picks(shuffler, songs, NEVER_REPEAT, 2)
    shuffler.back()
    third = shuffler.next(songs, NEVER_REPEAT)
    assert third not in order + [1]
