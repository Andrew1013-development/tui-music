# last.fm Scrobbling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Send TUIMusic's counted plays and the current song to the user's last.fm profile, keeping unsent plays until last.fm answers.

**Architecture:** `PlayTracker` reports when a pass starts and counts. Counted plays are saved to a table through `LibraryController`, and one daemon thread in `LastFM` sends them oldest first. The rules are pure functions in `app/core/scrobble.py`. The account row lives in `OnlineOptions`, shared by Settings and first setup.

**Tech Stack:** Python 3.14, Textual 8.2.8, stdlib `sqlite3`, `pylast` 7.1.0, `keyring`, `python-dotenv`, pytest.

**Spec:** [LASTFM_SPEC.md](./LASTFM_SPEC.md). Read it first: it holds the state table, the answer table and the reasons.

## Global Constraints

- Work on branch `last-fm`. Commit by path: the owner's changes to `requirements-dev.txt` and the staged removal of `.coverage` stay out of every commit.
- **Secrets:** never open or print `.env`. Never print the git history or a diff of `app/core/online/last_fm.py`: old versions hold a key and secret. Never log or `repr` a `LastFMNetwork`: its `repr` contains the session key.
- No test may reach last.fm, Discord, an audio device or the real keychain.
- `pylast` stays pinned to `7.1.0`. Add `python-dotenv==1.2.5` and `keyring==25.7.0`. `requirements.txt` has no final newline, so add one first.
- The UI thread never waits on the network or the keychain. `cf` is written only on the UI thread.
- All SQL is in `app/core/database.py`. Every write goes through `LibraryController`.
- Schema changes go only in the new `0004_unsent_scrobbles.sql`.
- Batches hold at most 50 plays.
- **Never run the app from the repo root**, and never open `database.db`, `config.toml` or `tuimusic.log` there: they are the owner's real library, settings and log, and migration 0004 would be applied to them. Use `verify-tui-music` or a temp folder.
- A library import holds the database's write lock until it ends, which can take minutes. Any code that writes, or reads, `unsent_scrobbles` must expect `sqlite3.OperationalError`.
- Match the surrounding style: comments only for a why the code can't show.
- End commit messages with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
- Run tests with `python -m pytest <path> -q -p no:cacheprovider`. Four `st_birthtime` failures in the folders view are known on some platforms.

## Review Focus

1. **Titles outside Latin script** (Vietnamese, Japanese) are sent unchanged. Task 5.
2. **last.fm returns the user name in another case** when signing in again: it is the same user, and their waiting plays are kept. Tasks 3 and 4.
3. **Signing out while a batch is in flight:** the late answer must not bring the account back or change the state. Task 5.
4. **Blank or space-padded values in `.env`:** padding is stripped, and a blank value counts as missing. Task 4.
5. **Pressing Sign in or "I've approved it" twice:** the second press does nothing while the first is working. Task 7.

## Files

| File | Change | Task |
|---|---|---|
| `app/core/scrobble.py` | new: pure rules | 1 |
| `app/core/tracker.py` | `Started`, `PlayCounted.started` | 2 |
| `app/core/migrations/0004_unsent_scrobbles.sql`, `database.py`, `controller.py` | the table and its access | 3 |
| `app/core/online/last_fm.py` | rewrite: account (4), sender (5) | 4, 5 |
| `app/core/config.py`, `requirements.txt` | `last_fm_user`, dependencies | 4 |
| `main.py`, `app/ui/main.py`, `app/core/orchestrator.py`, `app/core/textual/messages.py` | wiring | 4, 6, 7 |
| `app/ui/components/options.py`, `app/ui/styles/components/options.tcss` | the account row | 7 |
| `tests/formal/test_scrobble_delivery.py` | new: state machine over the real delivery code | 8 |
| docs | | 9 |

---

### Task 1: Scrobble rules

**Files:** Create `app/core/scrobble.py`, `tests/unit/test_scrobble_claude.py`

**Interfaces — Produces:**
```python
BATCH = 50

@dataclass(frozen=True)
class Scrobble:
    artist: str
    title: str
    started_at: int                  # Unix seconds, UTC
    album: str = ""
    album_artist: str = ""           # "" when it isn't sent
    track_number: int | None = None
    duration: int | None = None      # whole seconds

class Verdict(Enum): RETRY; SIGN_IN; KEY_REFUSED; UNKNOWN

def eligible(song: Song) -> bool
def to_scrobble(song: Song, started_at: float) -> Scrobble
def request_params(scrobbles: Sequence[Scrobble]) -> dict[str, str | int]
def verdict(code: int) -> Verdict
def keep_ignored(code: int) -> bool
def retry_wait(failures: int) -> float
```

- [ ] **Step 1: Write the failing tests**

`song(**changes)` is a helper: `dataclasses.replace` over a `Song` with artist "Radiohead", title "Karma Police", album "OK Computer", album artist "Radiohead", track 6, duration 261.7, file path `/music/06 karma.mp3`.

```python
@pytest.mark.parametrize("changes, expected", [
    ({}, True), ({"artist": ""}, False), ({"artist": "  "}, False),
    ({"title": "06 karma.mp3"}, False),  # the file name fallback
    ({"duration": 30.0}, False), ({"duration": 30.1}, True), ({"duration": 0.0}, False),
])
def test_eligible(changes, expected): assert eligible(song(**changes)) is expected

@pytest.mark.parametrize("raw, sent", [(3, 3), ("3/12", 3), ("07", 7), (0, None), ("A1", None), (None, None), ("", None)])
def test_track_number(raw, sent): assert to_scrobble(song(track_number=raw), 0).track_number == sent

@pytest.mark.parametrize("artist, album_artist, sent", [
    ("Radiohead", "Radiohead", ""),
    ("Tyler, The Creator", "Tyler", ""),  # the importer's guess, not a tag
    ("Thom Yorke", "Various Artists", "Various Artists"),
    ("Radiohead", None, ""),
])
def test_album_artist(artist, album_artist, sent):
    assert to_scrobble(song(artist=artist, album_artist=album_artist), 0).album_artist == sent

def test_times_are_whole_seconds():
    s = to_scrobble(song(), 1700000000.9)
    assert (s.started_at, s.duration) == (1700000000, 261)

def test_request_params_index_each_play_and_leave_out_unknown_fields():
    assert request_params([Scrobble("A", "T", 5), Scrobble("B", "U", 6, "Al", "AA", 2, 90)]) == {
        "artist[0]": "A", "track[0]": "T", "timestamp[0]": 5,
        "artist[1]": "B", "track[1]": "U", "timestamp[1]": 6,
        "album[1]": "Al", "albumArtist[1]": "AA", "trackNumber[1]": 2, "duration[1]": 90,
    }

def test_verdicts():
    for code in (8, 11, 16, 29, 500, 502, 503, 504): assert verdict(code) is Verdict.RETRY
    for code in (4, 9, 14, 15, 17): assert verdict(code) is Verdict.SIGN_IN
    for code in (10, 13, 26): assert verdict(code) is Verdict.KEY_REFUSED
    for code in (6, 7, 99): assert verdict(code) is Verdict.UNKNOWN

def test_only_the_daily_limit_keeps_an_ignored_play():
    assert [c for c in range(1, 8) if keep_ignored(c)] == [5]

def test_retry_wait_doubles_to_half_an_hour():
    assert [retry_wait(n) for n in range(1, 8)] == [60, 120, 240, 480, 960, 1800, 1800]
```

- [ ] **Step 2:** Run `tests/unit/test_scrobble_claude.py`. Expected: import error for `app.core.scrobble`.
- [ ] **Step 3:** Implement the module. It imports only the standard library and `Song`. "First name" is the text before the first comma, stripped, as `Database._split_artists` does.
- [ ] **Step 4:** Run it again. Expected: all pass.
- [ ] **Step 5:** Commit: `Add the rules for what last.fm is sent`.

---

### Task 2: Tracker reports when a pass starts

**Files:** Modify `app/core/tracker.py`, `tests/unit/test_tracker_claude.py`

**Interfaces — Produces:**
```python
@dataclass(frozen=True)
class Started:
    song_id: int

@dataclass(frozen=True)
class PlayCounted:
    song_id: int
    started: float = field(compare=False)  # monotonic: when this pass first played
```
`tick()` returns `Started` first in its list, on the first tick of a pass with `playing=True`. After a loop that is the tick following the one that ended the pass.

- [ ] **Step 1: Write the failing tests.** In the existing helper, `PLAY` becomes `PlayCounted(1, 0.0)`, and `Player.tick` moves `Started` events into a new `self.starts` list of `(now, event)`, as it does for `Listened`, so the existing assertions stay exact.

```python
def test_a_pass_starts_once_and_its_play_carries_that_time():
    player = Player(200)                       # starts at now = 100.0
    player.run(150)
    assert player.starts == [(100.0, Started(1))]
    assert [e.started for e in player.events if isinstance(e, PlayCounted)] == [100.0]

def test_pausing_and_seeking_back_do_not_start_a_pass():
    player = Player(200)
    player.run(20); player.toggle(); player.run(5); player.toggle(); player.run(5); player.seek(-15); player.run(5)
    assert len(player.starts) == 1

def test_each_loop_pass_starts_and_counts_with_its_own_time():
    player = Player(40, loop=True)
    player.run(75)
    plays = [e for e in player.events if isinstance(e, PlayCounted)]
    assert len(player.starts) == 2
    assert [p.started for p in plays] == [at for at, _ in player.starts]

def test_a_song_restored_paused_starts_when_it_first_plays():
    tracker = PlayTracker()
    tracker.start(1, 200.0); tracker.seeked(60.0)
    assert tracker.tick(10.0, 60.0, False, True) == []
    assert tracker.tick(500.0, 60.0, True, True) == [Started(1)]
```

- [ ] **Step 2:** Run the file. Expected: import error for `Started`.
- [ ] **Step 3:** Implement. Keep the start time per pass and clear it in `_new_pass`. If a pass ends without a playing tick, use that tick's `now`. In `MainScreen.track_playback`, skip `Started` for now so `count_event` never receives it.
- [ ] **Step 4:** Run `tests/unit/test_tracker_claude.py tests/integration/test_app_startup_claude.py`. Expected: all pass. Fix any other `PlayCounted(` construction that needs the new argument.
- [ ] **Step 5:** Commit: `Report when each pass through a song starts`.

---

### Task 3: The unsent-plays table

**Files:** Create `app/core/migrations/0004_unsent_scrobbles.sql`. Modify `app/core/database.py`, `app/core/controller.py`. Test in `test_database_claude.py`, `test_controller_claude.py`, `test_migrations_claude.py`.

**Interfaces**
- Consumes: `Scrobble`, `BATCH` (Task 1).
- Produces:
```python
# Database
def add_scrobble(self, username: str, scrobble: Scrobble) -> int
def get_scrobbles(self, username: str, limit: int = BATCH) -> list[tuple[int, Scrobble]]  # oldest first: started_at, then id
def delete_scrobbles(self, ids: Sequence[int]) -> None
def delete_scrobbles_except(self, username: str) -> None   # "" deletes all
# LibraryController: post no DatabaseUpdate
def save_scrobble(self, username: str, scrobble: Scrobble) -> int
def delete_scrobbles(self, ids: Sequence[int]) -> None
def delete_scrobbles_except(self, username: str) -> None
```

- [ ] **Step 1: Write the failing tests**

```python
class TestScrobbles:
    def test_come_back_whole_and_oldest_first(self, db):
        new, old = Scrobble("B", "Trễ giờ cơm", 20, "Al", "AA", 2, 90), Scrobble("黒", "黒い涙", 10)
        db.add_scrobble("ann", new); db.add_scrobble("ann", old)
        assert [s for _, s in db.get_scrobbles("ann")] == [old, new]
    def test_limit(self, db):
        for t in range(60): db.add_scrobble("ann", Scrobble("A", "T", t))
        assert [s.started_at for _, s in db.get_scrobbles("ann")] == list(range(50))
    def test_users_never_mix_and_case_does_not_matter(self, db):
        db.add_scrobble("Ann", Scrobble("A", "T", 1)); db.add_scrobble("bob", Scrobble("A", "T", 2))
        assert [s.started_at for _, s in db.get_scrobbles("ann")] == [1]
        db.delete_scrobbles_except("ANN")
        assert len(db.get_scrobbles("Ann")) == 1 and db.get_scrobbles("bob") == []
    def test_delete_by_id(self, db): ...        # add two, delete the first id, the second remains
    def test_purge_keeps_them(self, db): ...    # add one, db._purge_database(), it remains
```
Controller: `save_scrobble` stores the row and posts nothing; `reset()` leaves no scrobbles. Migration: a version 3 file with one song migrates to 4, keeps the song, and has an empty `unsent_scrobbles`.

- [ ] **Step 2:** Run the three files. Expected: the new tests fail on missing attributes.
- [ ] **Step 3:** Implement. Columns: `id INTEGER PRIMARY KEY AUTOINCREMENT`, `username TEXT NOT NULL COLLATE NOCASE`, `artist TEXT NOT NULL`, `title TEXT NOT NULL`, `album TEXT NOT NULL DEFAULT ''`, `album_artist TEXT NOT NULL DEFAULT ''`, `track_number INTEGER`, `duration INTEGER`, `started_at INTEGER NOT NULL`. Use the connection pattern of `add_listened`. `LibraryController.reset` calls `delete_scrobbles_except("")` last. If that raises `sqlite3.Error` it is logged, not raised, because a half-finished Reset is worse: the settings are already back to defaults, and the next launch deletes every row that isn't the current user's (Task 5). Leave `_purge_database` alone.
- [ ] **Step 4:** Run the three files and `tests/formal`. Expected: all pass.
- [ ] **Step 5:** Commit: `Keep unsent scrobbles in the database`.

---

### Task 4: Account, credentials and log safety

**Files:** Rewrite `app/core/online/last_fm.py`. Modify `app/core/config.py`, `app/core/textual/messages.py`, `main.py` (loggers only), `requirements.txt`, `tests/conftest.py`. Create `tests/integration/test_last_fm_claude.py`.

The rewrite replaces the owner's uncommitted edit, as agreed in the spec. Write the file whole without printing its history.

**Interfaces**
- Consumes: `delete_scrobbles_except` (Task 3).
- Produces:
```python
class State(Enum): NO_API_KEY; SIGNED_OUT; SIGNED_IN; EXPIRED; KEY_REFUSED

class LastFMError(Exception): ...          # str() is the message for the user
class NotApproved(LastFMError): ...        # code 14
class LinkExpired(LastFMError): ...        # code 15

class LastFM:
    def __init__(self, app, network_factory=None, keychain=None, retry_wait=scrobble.retry_wait)
        # None means LastFMNetwork and keyring, looked up in the module at call time so tests can replace them
    state: State                           # property
    username: str                          # property: cf.last_fm_user
    def begin_sign_in(self) -> str         # blocking; the link to approve
    def finish_sign_in(self, url: str) -> bool  # blocking; False if the keychain couldn't store the key
    def sign_out(self) -> None             # UI thread; returns at once
    def load_session(self) -> None         # blocking; reads the keychain. Task 5's thread calls it first

# Configuration
last_fm_user: str                          # online.last_fm_user, default ""
# messages.py
class LastFMUpdate(AppMessage):
    def __init__(self, notice: str | None = None)
```

**Decisions**
- The key and secret come from the environment, then from `dotenv_values(ENV_FILE)`. `ENV_FILE = ".env"` is a module constant, relative to the current folder, so the test guard can move it: tests run from the repo root, where the owner's real `.env` is.
- Keychain entry: service `"TUIMusic last.fm"`, user name = the last.fm user name. Any exception from it is logged without the key and treated as in the spec.
- State order: no API key, no user name, key refused, no session key, signed in. Until `load_session` has run, a user name counts as signed in.
- `finish_sign_in` does the network, keychain and `delete_scrobbles_except` work on the calling thread. It then sets `cf.last_fm_user`, `cf.last_fm = True` and the session through `app.call_from_thread`, and clears a refused key. If `delete_scrobbles_except` fails because the database is locked, sign-in still succeeds: the sender reads only the current user's rows, and the cleanup is retried (Task 5).
- `sign_out` sets `cf.last_fm_user = ""` and `cf.last_fm = False`, forgets the session, then cleans up the keychain entry and the user's plays off the UI thread. In this task that is a daemon thread; Task 5 moves it onto the sender.
- `main.py` sets `pylast`, `httpx` and `httpcore` to `WARNING` next to the `urllib3` line.

- [ ] **Step 1: Add the guard.** In `tests/conftest.py`, an automatic fixture deletes `LASTFM_API_KEY` and `LASTFM_API_SECRET` from the environment, points `app.core.online.last_fm.ENV_FILE` into `tmp_path`, replaces `app.core.online.last_fm.keyring` with an in-memory `FakeKeychain` (`get_password`, `set_password`, `delete_password`, and a `broken` flag that makes each raise), and replaces `LastFMNetwork` there with a function that raises `AssertionError("a test tried to reach last.fm")`.
- [ ] **Step 2: Write the failing tests.** A `make_last_fm(user="", key=None, api_key=True)` factory builds a fake app with a real `Configuration` and `Database` in `tmp_path`, a real `LibraryController`, a recorded `post_message`, and `call_from_thread = lambda f, *a: f(*a)`. The test module replaces `SessionKeyGenerator` with a fake.

```python
@pytest.mark.parametrize("user, key, api_key, state", [
    ("", None, False, State.NO_API_KEY), ("ann", "k", False, State.NO_API_KEY),
    ("", None, True, State.SIGNED_OUT), ("ann", "k", True, State.SIGNED_IN), ("ann", None, True, State.EXPIRED),
])
def test_state_after_load(...): ...

def test_a_missing_api_key_leaves_the_saved_setting_alone   # cf.last_fm stays True
def test_env_values_are_stripped_and_blank_means_missing    # .env "LASTFM_API_KEY=  " -> NO_API_KEY; "'  abc '" -> "abc"
def test_the_environment_wins_over_the_env_file
def test_nothing_else_in_env_reaches_the_process            # LASTFM_PASSWORD not in os.environ
def test_signing_in_saves_the_account_and_turns_the_switch_on
    # returns True; cf.last_fm_user == "ann"; cf.last_fm is True; keychain holds the key; "ann's key" not in config.toml text
def test_a_broken_keychain_still_signs_in_until_quit        # returns False; SIGNED_IN; a new LastFM on the same folder is EXPIRED
def test_a_different_user_drops_the_first_users_plays
def test_the_same_user_in_another_case_keeps_their_plays    # "Ann" then "ann"
@pytest.mark.parametrize("code, error", [(14, NotApproved), (15, LinkExpired), (11, LastFMError)])
def test_a_failed_approval_changes_nothing(...)
def test_signing_out_forgets_the_account_key_and_plays      # wait for the cleanup with a polling helper
def test_no_session_key_in_the_log_at_debug(caplog)         # import main's logger levels, sign in, key not in caplog.text
```

- [ ] **Step 3:** Run the new file. Expected: failures on missing names.
- [ ] **Step 4:** `pip install python-dotenv==1.2.5 keyring==25.7.0`, add both to `requirements.txt`, and implement.
- [ ] **Step 5:** Run the new file, `tests/unit/test_config_claude.py`, then the full suite. Expected: all pass.
- [ ] **Step 6:** Commit: `Sign in to last.fm on its website, with the session key in the keychain`.

---

### Task 5: The sender

**Files:** Modify `app/core/online/last_fm.py`, `tests/integration/test_last_fm_claude.py`

**Interfaces**
- Consumes: everything from Tasks 1, 3 and 4.
- Produces:
```python
def start(self) -> None                       # starts the daemon thread; its first act is load_session
def wake(self) -> None                        # there may be something to send
def now_playing(self, song: Song) -> None     # UI thread; only queues
def prepare(self, song: Song, started_at: float) -> tuple[str, Scrobble] | None
    # (user name, play) if this play should be saved now, else None
def _step(self) -> None
    # one pass of the thread, never waiting on the queue: handle what is queued, send the latest now playing,
    # then send one batch if one is due. The thread is a loop around it plus the wait. Tests and Task 8 drive it without a thread.
```

**Decisions**
- `prepare` returns a value only when `cf.last_fm` is on, a user name is set and the song is eligible. The state doesn't matter.
- On start, after `load_session`, the thread calls `delete_scrobbles_except(cf.last_fm_user)`, which finishes any sign-out that a quit cut short.
- Before each request the thread checks again that the switch is on and the state is `SIGNED_IN`.
- The thread remembers the session it sent with. If the account has changed by the time the answer arrives, it ignores a `SIGN_IN` or `KEY_REFUSED` verdict.
- The batch goes through `pylast._Request(network, "track.scrobble", request_params(batch)).execute()`. It reads one `ignoredMessage` `code` per `scrobble` element, in order. A different number of answers than plays counts as an unreadable response.
- `WSError.status` can be text or an integer, so convert it. `NetworkError` and `MalformedResponseError` mean `RETRY`. An unexpected exception is logged and also means `RETRY`, so the thread never dies.
- After last.fm answers, the answered plays are deleted before anything else is sent. If the database is locked, only that delete is retried, about every second, and nothing is sent until it works. Sending again would repeat scrobbles on a public profile. A read or cleanup that hits the lock is also retried.
- Posts `LastFMUpdate("last.fm needs you to sign in again. Open Settings.")` on `SIGN_IN` and `LastFMUpdate("last.fm refused the API key in .env.")` on `KEY_REFUSED`, once each time the state changes. When `load_session` changes the state it posts `LastFMUpdate()` with no notice.

- [ ] **Step 1: Write the failing tests.** `FakeLastFM` replaces `pylast._Request` and `update_now_playing`. It records each request, returns scripted answers (a list of ignored codes, or an exception) and accepts everything by default. Use the polling helper, and `retry_wait=lambda n: 0.01` where a retry is expected.

```python
def test_waiting_plays_go_oldest_first_in_batches_of_50      # 120 plays -> requests of 50, 50, 20 in started_at order; table empty
def test_unsent_plays_survive_a_restart                       # NetworkError, new LastFM on the same folder, then sent
def test_vietnamese_and_japanese_titles_arrive_unchanged
def test_ignored_plays_are_deleted_and_logged                 # codes [0, 1, 3] -> table empty; the two titles in the log
def test_the_daily_limit_keeps_the_play                       # code 5
@pytest.mark.parametrize("error", [WSError 8, 11, 16, "29", 500, 503, NetworkError, MalformedResponseError])
def test_temporary_errors_keep_and_retry(error)               # same play sent again, then deleted once
def test_a_refused_session_keeps_plays_and_asks_to_sign_in    # code "9": EXPIRED, keychain entry gone, one notice, no more requests
def test_a_refused_key_keeps_plays_and_stops                  # code "10": KEY_REFUSED, keychain entry kept, one notice
def test_one_bad_play_does_not_take_the_batch                 # batch -> code 6; singles: only the bad one -> 6; table empty, bad title logged
def test_when_every_single_play_is_refused_all_are_kept
def test_switching_off_stops_retries_and_on_resumes
def test_signing_out_during_a_request_is_final                # answer "9" arrives after sign_out: SIGNED_OUT, no notice
def test_a_locked_database_never_sends_a_play_twice           # delete_scrobbles raises "database is locked" twice after an accepted batch: one request in all, table empty at the end
def test_an_interrupted_cleanup_is_finished_later             # delete_scrobbles_except raises once during sign-in as another user: the first user's rows go on a later step
def test_now_playing_sends_the_latest_only_and_never_retries
def test_an_ineligible_song_is_not_announced
@pytest.mark.parametrize("enabled, user, expected", [(True, "ann", True), (False, "ann", False), (True, "", False)])
def test_prepare_follows_the_switch_and_the_account(...)
def test_prepare_still_saves_when_expired_or_without_an_api_key
def test_pylast_request_still_returns_the_answer
    # the real pylast._Request with _download_response replaced by a canned track.scrobble XML answer: execute() exposes ignoredMessage codes
```

- [ ] **Step 2:** Run the file. Expected: the new tests fail on missing names.
- [ ] **Step 3:** Implement the thread with one `queue.Queue`, as `RichPresence` does. `now_playing`, `wake` and sign-out cleanup are items on it. The wait is `retry_wait(failures)` after a failure, otherwise none.
- [ ] **Step 4:** Run the file three times. Expected: all pass each time, with no thread left failing in the output.
- [ ] **Step 5:** Commit: `Send saved plays and the current song to last.fm`.

---

### Task 6: Connect the player, launch and reset

**Files:** Modify `main.py`, `app/ui/main.py`, `app/core/orchestrator.py`. Test in `test_app_startup_claude.py`, `test_orchestrator_claude.py`.

**Interfaces**
- Consumes: `Started`, `PlayCounted.started`, `LastFM`, `save_scrobble`.
- Produces: `self.app.lf: LastFM`, created in `TUIMusic.__init__` after `library`, started in `on_mount`. `MainScreen.save_scrobble(username: str, scrobble: Scrobble)`, a thread worker.

- [ ] **Step 1: Write the failing tests.** `make_real_app` replaces `main.LastFM` with a `create_autospec` fake whose `state` is `State.SIGNED_OUT`, `username` is `""` and `prepare` returns `None`. The fake app in `test_orchestrator_claude.py` gets the same.

```python
async def test_a_song_is_announced_once_it_plays              # lf.now_playing called once with the song; none for a song restored paused
async def test_a_counted_play_is_saved_with_its_start_time
    # monotonic and time patched: prepare gets (song, time() - (monotonic() - started)); its return value lands in the table; lf.wake called
async def test_a_removed_song_is_still_scrobbled              # record_play raises ValueError, the scrobble is saved
async def test_a_locked_database_delays_the_scrobble          # save_scrobble raises sqlite3.OperationalError("database is locked") twice, then saves
async def test_the_app_starts_with_the_real_last_fm_and_no_env_file
async def test_reset_signs_out_before_it_resets               # order: "sign out" comes before "reset"
```

- [ ] **Step 2:** Run both files. Expected: the new tests fail.
- [ ] **Step 3:** Implement. In `track_playback`, `Started` calls `lf.now_playing(self.now_playing)` and goes no further. For `PlayCounted`, call `lf.prepare` on the UI thread and start `save_scrobble` if it returns a value, in addition to `count_event`. The worker retries every second while the database is locked or busy and stops when it is cancelled. It logs any other `sqlite3.Error` and gives up. `AppReset` calls `lf.sign_out()` right before `library.reset()`.
- [ ] **Step 4:** Run both files, then the full suite. Expected: all pass.
- [ ] **Step 5:** Commit: `Scrobble counted plays`.

---

### Task 7: The account row

**Files:** Modify `app/ui/components/options.py`, `app/ui/styles/components/options.tcss`, `app/core/orchestrator.py`, `tests/integration/conftest.py`, `test_settings_view_claude.py`, `test_first_setup_claude.py`, `test_orchestrator_claude.py`.

**Interfaces**
- Consumes: `LastFM`, `State`, `NotApproved`, `LinkExpired`, `LastFMError`, `LastFMUpdate`.
- Produces: `OnlineOptions.show_last_fm() -> None`. Widget ids: `#last_fm` (Switch), `#last_fm_status` (Label, markup off), `#last_fm_sign_in` and `#last_fm_sign_out` (Buttons). Fixture `fake_lf`, and `lf=` on `make_harness_app`.

**Exact copy** (label · visible buttons · switch)

| State | Copy |
|---|---|
| `NO_API_KEY` | `Needs an API key in .env` · none · disabled, shows `cf.last_fm` |
| `SIGNED_OUT` | `Not signed in` · `Sign in` · disabled, off |
| approving (kept in the widget) | `Approve TUIMusic at <link>` · `I've approved it` · disabled, off |
| `SIGNED_IN` | `Signed in as <name>` · `Sign out` · enabled |
| `EXPIRED` | `Sign in again as <name>` · `Sign in`, `Sign out` · enabled |
| `KEY_REFUSED` | `last.fm refused the API key in .env` · `Sign out` · enabled |

The switch label is `Scrobble to last.fm`. Notifications are titled `last.fm`: not approved, `TUIMusic isn't approved yet. Approve it in your browser first.`; keychain failure, `No keychain found, so you'll need to sign in again after you quit.`; other errors, the exception's text.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(...)  # every row of the table: label, visible buttons, switch value and disabled
async def test_the_row_shows_each_state(...)
async def test_signing_in_opens_the_link_then_finishes        # open_url called with the link; the link is in the label; then "Signed in as ann", switch on
async def test_not_approved_yet_keeps_the_link
async def test_an_expired_link_goes_back_to_sign_in
async def test_a_second_press_while_working_does_nothing      # begin_sign_in blocked on an Event; two presses, one call; same for finish_sign_in
async def test_a_session_that_only_lasts_until_quit_says_so   # finish_sign_in returns False
async def test_the_switch_saves_and_wakes_the_sender          # cf.last_fm follows; lf.wake called
async def test_showing_a_state_does_not_write_the_setting     # NO_API_KEY with cf.last_fm True: still True after mounting
async def test_last_fm_update_notifies_and_refreshes_the_row  # with a notice: app.notify; without: only the refresh; also while first setup is open
```
Replace the two assertions that the switch is absent: in Settings keep only the `#library_update` one and rename the test to match; in first setup expect `#last_fm` present, off and disabled.

- [ ] **Step 2:** Run the three view and orchestrator files. Expected: the new tests fail.
- [ ] **Step 3:** Implement. Sign-in calls run in thread workers, with the button disabled until they return. Set the switch inside `prevent(Switch.Changed)`, so showing a state never writes `cf`. The orchestrator handles `LastFMUpdate` by notifying if there is a notice, then calling `show_last_fm` on each mounted `OnlineOptions` in the screen stack.
- [ ] **Step 4:** Run the full suite. Expected: all pass.
- [ ] **Step 5:** Commit: `Offer last.fm in Settings and first setup`.

---

### Task 8: Formal check of delivery

The owner asked for formal verification. As with `tests/formal/test_library_sync.py`, this is a Hypothesis state machine over the real code, so it also runs in `.github/workflows/formal.yml`.

**Files:** Create `tests/formal/test_scrobble_delivery.py`

**Interfaces — Consumes:** `LastFM` (`prepare`, `_step`, `load_session`, `begin_sign_in`, `finish_sign_in`, `sign_out`, `state`), `LibraryController`, a real `Database` and `Configuration` on temp files, and the fake network and keychain from Task 5. No thread: the machine calls `_step`, with `retry_wait=lambda n: 0`.

**Actions:** count a play (unique `started_at`); switch on or off; sign in as `ann`, `Ann` or `bob`; sign out; sign out while a request is in flight; step; restart (a new `LastFM` on the same files); purge; reset; lock the database for the next write. last.fm's next answer is one of: accept all, ignore some plays (codes 1, 3, 5), each error group in the spec's answer table, a network error, a timeout after accepting.

**Properties, checked against a simple model of every play:**
1. **Accounts never mix:** last.fm never gets a play under a session of a user who didn't make it.
2. **Nothing is lost:** a saved play is in the table until last.fm answers for it or the user deletes it (sign-out, reset, another user signing in).
3. **Nothing repeats:** last.fm accepts a play once, unless a timeout after accepting happened to it.
4. **Order:** each request holds the oldest waiting plays, oldest first, 50 at most.
5. **Off means off:** no request and no save while the switch is off or nobody is signed in.
6. **Refusals stop:** after a sign-in or key refusal there is no request until sign-in or restart.
7. **It finishes:** at the end of every run, signed in, switched on, unlocked and with last.fm accepting, the table empties in a bounded number of steps.

- [ ] **Step 1:** Write the state machine and the model.
- [ ] **Step 2:** Add an exhaustive check: every sequence of up to 3 actions over a reduced action set, in under 60 s. Hypothesis samples; this leaves no short sequence out.
- [ ] **Step 3:** Prove it can fail. In a scratch copy, break each property once in the real code (for example, drop the user filter, delete before the answer, skip the switch check) and confirm the check catches all seven. Record the results in the report.
- [ ] **Step 4:** Run `tests/formal`. Expected: all pass. Report any real bug it finds instead of weakening a property.
- [ ] **Step 5:** Commit: `Check scrobble delivery with a state machine`.

---

### Task 9: Docs and proof in the real app

**Files:** Modify `docs/CONFIGURATION.md`, `INSTALLATION.md`, `SCHEMA.md`, `CHANGELOG.md`, `ROADMAP.md`, `CLAUDE.md`, and the local, gitignored `.claude/skills/verify-tui-music/scripts/drive.py`.

- [ ] **Step 1: Docs.** `CONFIGURATION.md`: `last_fm`, `last_fm_user`, the two `.env` names, and where the session key is kept. `INSTALLATION.md`: create an API account at https://www.last.fm/api/account/create, put `LASTFM_API_KEY` and `LASTFM_API_SECRET` in `.env` in the folder TUIMusic starts from, sign in; and the Linux keychain limit. `SCHEMA.md`: the table, and why it has a user name and no link to songs. `CHANGELOG.md`: the feature, and replace the line saying the switch isn't offered. `ROADMAP.md`: tick last.fm, and drop `pylast` from the unused list. `CLAUDE.md`: `lf` in the services list, the save-then-send path, and the rule that tests never reach last.fm.
- [ ] **Step 2: Stub `drive.py`.** Before any run, replace `LastFM`'s network and keychain with recorders that write `lastfm.jsonl`, as `PresenceRecorder` does for Discord.
- [ ] **Step 3: Drive the app** with `verify-tui-music`: capture the row with no key, sign in through the stub, play a song past its threshold, and show one now playing and one scrobble in `lastfm.jsonl` with an empty table.
- [ ] **Step 4:** Run `pytest --cov=app`, then `verify-library-sync`. Expected: both pass.
- [ ] **Step 5:** Commit: `Document last.fm scrobbling`.
- [ ] **Step 6:** Run `security-review` on the branch and fix what it finds.
- [ ] **Step 7: Owner's check.** The owner signs in with their own account, then plays one song online and one with the network off, reconnects, and sees both on their profile with the right times.
- [ ] **Step 8:** Ask the owner before pushing and opening the PR.
