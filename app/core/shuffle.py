import random
from collections import defaultdict
from collections.abc import Sequence
from typing import Protocol

# playback.shuffle_algorithm in config.toml
BALANCED = 0 # every song once per pass, with each artist's songs spread evenly through it
TRUE_RANDOM = 1 # any listed song, every time: repeats can come at once
NEVER_REPEAT = 2 # every song once per pass, in plain random order

class ShuffleSong(Protocol):
    id: int
    artist: str

class Shuffler:
    """Picks the next song while shuffle is on, and remembers what played so it can step back. Pure: no Textual or audio.

    Balanced and Never repeat play every listed song once before any repeats (a pass).
    Balanced places each artist's songs evenly through the pass, from a random start,
    like Spotify's (https://medium.com/immensity/how-spotifys-shuffle-algorithm-works-19e963e75171) without the jitter."""

    def __init__(self, rng: random.Random | None = None):
        self._rng = rng or random.Random()
        self._order: list[int] = [] # this pass
        self._heard: set[int] = set() # songs already played in this pass
        self._made_for: tuple[frozenset[int], int] | None = None # the list and algorithm the pass was made for
        self._history: list[int] = []

    def next(self, songs: Sequence[ShuffleSong], algorithm: int) -> int | None:
        """The id of the song to play next, from songs (the listed ones), or None if there are none."""
        if not songs:
            return None
        if algorithm == TRUE_RANDOM:
            pick = self._rng.choice(songs).id
        else:
            listed = frozenset(song.id for song in songs)
            if self._made_for != (listed, algorithm): # a search or a library change: a new order, same pass
                self._made_for = (listed, algorithm)
                self._order = self._shuffled(songs, algorithm)
                self._heard &= listed
            left = [song_id for song_id in self._order if song_id not in self._heard]
            if not left: # every song played: start a new pass
                self._order = self._shuffled(songs, algorithm)
                if len(self._order) > 1 and self._history and self._order[0] == self._history[-1]:
                    self._order.append(self._order.pop(0)) # the song that just played doesn't open the new pass
                self._heard = set()
                left = self._order
            pick = left[0]
        self.played(pick)
        return pick

    def played(self, song_id: int) -> None:
        """A song started: back() returns to it, and this pass doesn't pick it again."""
        if not self._history or self._history[-1] != song_id:
            self._history.append(song_id)
        self._heard.add(song_id)

    def back(self) -> int | None:
        """The song that played before the current one, one further each call; None before the first."""
        if len(self._history) < 2:
            return None
        self._history.pop()
        return self._history[-1]

    def _shuffled(self, songs: Sequence[ShuffleSong], algorithm: int) -> list[int]:
        if algorithm == NEVER_REPEAT:
            order = [song.id for song in songs]
            self._rng.shuffle(order)
            return order
        by_artist: dict[str, list[int]] = defaultdict(list)
        for song in songs:
            by_artist[song.artist.casefold()].append(song.id)
        placed = []
        for ids in by_artist.values():
            self._rng.shuffle(ids)
            start = self._rng.random()
            placed += [((k + start) / len(ids), song_id) for k, song_id in enumerate(ids)] # 1/n apart
        placed.sort()
        return [song_id for _, song_id in placed]
