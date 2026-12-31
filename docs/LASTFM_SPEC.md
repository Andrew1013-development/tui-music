# last.fm scrobbling: design

Date: 2026-12-31 · Branch: `last-fm` · Status: **approved by the owner on 2026-12-31** · Plan: [LASTFM_PLAN.md](./LASTFM_PLAN.md)

"Owner" marks a decision the owner made. "Call" marks one made while writing this spec, which the owner can overturn.

## 1. Intent

TUIMusic already decides when a song counts as played, using the last.fm rule. This feature sends those plays to the user's last.fm profile and shows the current song there. Plays made offline are kept and sent later.

**Goals**
- Every eligible play reaches last.fm once, in order, with the time the song started.
- Losing the connection, quitting or crashing loses no saved play. Only last.fm refusing a play, or the user (section 4), deletes one.
- The switch does what it says: off means nothing is recorded for last.fm and nothing is sent.
- The app starts and plays music normally with no API key, no `.env`, no keychain and no network.

**Non-goals**
- ListenBrainz (owner). It can extend the table with a later migration.
- Loving tracks, importing scrobble history, or showing last.fm data in the app.
- Reading tags from WAV and AAC files.

**Must never happen**
- One account's plays reach another account.
- A secret, session key or password appears in the log, the repo or `config.toml`.
- A test run scrobbles to a real profile.
- The UI thread waits on the network or the keychain.

## 2. Approaches considered

| | How | Trade-off |
|---|---|---|
| **A. Save first, then send (owner's choice)** | Each play goes into a table. One background thread sends the oldest first and deletes what last.fm answered. | One path online and offline, so order holds and saved plays survive a crash. Costs one database write per play. |
| B. Send first, save on failure | The worker that counts the play also sends it. | No extra write online, but workers overlap, so order breaks. Needs a second path for resending. |
| C. Save first, send on a timer | A timer sends what is waiting every few minutes. | Least code, but plays show up late and now playing needs its own path. |

## 3. What the user sees

The controls are in `OnlineOptions`, so Settings and first setup both show them.

| State | Row | Switch |
|---|---|---|
| No API key | `Needs an API key in .env` | disabled, shows the saved setting |
| Signed out | `Not signed in` · **Sign in** | disabled, off |
| Approving | `Approve TUIMusic at <link>` · **I've approved it** | disabled, off |
| Signed in | `Signed in as <name>` · **Sign out** | enabled |
| Sign-in expired | `Sign in again as <name>` · **Sign in** · **Sign out** | enabled |
| API key refused | `last.fm refused the API key in .env` · **Sign out** | enabled |

- **Sign in** gets a link in a worker, opens it with `App.open_url`, and also shows it as text for terminals that can't open a browser.
- **I've approved it** asks last.fm for the session key. If the user hasn't approved yet (code 14), a notification says so and the row stays. If the link expired (code 15) or the request failed, a notification says why. An expired link returns the row to its previous state.
- Signing in turns the switch on (owner). Only signing in or out, Reset and the user change the saved setting: a missing or refused key never does, so fixing `.env` and relaunching picks up where it left off. (call)
- Being offline shows nothing (owner). The user is notified once when last.fm stops accepting the session, and once when the API key is refused.
- If the keychain can't store the session key, the user stays signed in until they quit, and a notification says so (owner).

## 4. Rules

### Which plays are scrobbled
A play is saved for last.fm when `PlayTracker` reports `PlayCounted`, the switch is on, a user is signed in or was until the session expired or the key went missing or was refused (`last_fm_user` is set), and the song:
- has an artist,
- has a title that came from its tags. A title equal to the file name is the fallback, which last.fm asks clients not to send,
- is longer than 30 s. This also excludes an unknown length (`0.0`).

With loop on, each pass that counts as a play is its own scrobble. Local play counts don't change.

### What is sent
Artist, title and start time (Unix seconds, UTC) always. When known: album, duration in whole seconds, track number as an integer (`3/12` becomes `3`; anything without leading digits is left out), and the album artist.

The album artist is left out when it equals the artist or the artist's first comma-separated name. (call) Import fills a missing album artist tag with that first name (`_get_or_create_album`), so "Tyler, The Creator" would otherwise be sent as album artist "Tyler". A real tag that happens to match is left out too, which is harmless because the field is optional.

The text is stored with the play, never looked up later, because song ids restart after a purge and Update can delete songs.

### Now playing
Sent when a pass through a song starts playing. That covers a new song, each loop pass, and a restored song once it actually plays. The same song rules apply. Only the latest one matters. It is never saved or retried, and pausing sends nothing.

### Answers from last.fm

| Answer | Action |
|---|---|
| Accepted | Delete the play. |
| Ignored, except for the daily limit (`ignoredMessage` code other than 0 or 5) | Delete it, and log the song and the reason. |
| Ignored for the daily limit (`ignoredMessage` code 5) | Keep it, retry later. (call) |
| Error 8, 11 or 16, HTTP 500, 502, 503 or 504, network error, unreadable response | Keep, retry later. Code 8 is a call: pylast names it "operation failed". `pylast` reports those HTTP codes as `WSError`, not `NetworkError`. |
| Error 29 (rate limit) | Keep, retry later. (call) |
| Error 4, 9, 14, 15 or 17 (sign-in refused) | Keep. Delete the session key, move to the expired state, notify. |
| Error 10, 13 or 26 (API key refused) | Keep. Move to the "API key refused" state and stop sending until the next launch, notify once. (call) Deleting plays over a wrong key in `.env` would lose them all. |
| Any other error | Send that batch's plays one at a time, once. If at least one is accepted, delete the ones refused and log them. If none is, keep them all and retry later. (call) One bad play can't take 49 good ones with it, and a fault at last.fm can't erase the backlog. A lone bad play goes once a later play is accepted beside it. |

**Retry timing (call):** at launch, whenever a new play is saved, and otherwise after 1 minute, doubling to at most 30. A success resets the wait.

### Switch, sign-out, reset and purge (owner)

| Action | Unsent plays | Session key |
|---|---|---|
| Switch off | kept, not sent; new plays not saved | kept |
| Switch on | sent | kept |
| Sign out | deleted | deleted |
| Sign in as the same user after expiry | sent | replaced |
| Sign in as a different user | the other user's plays are deleted | replaced |
| Purge library | kept | kept |
| Reset | deleted | deleted |

## 5. Structure

| Part | Responsibility |
|---|---|
| `app/core/scrobble.py` (new) | Pure rules: is a song eligible, what fields to send, what an answer means, how long to wait. No Textual, network or database imports. |
| `app/core/online/last_fm.py` (rewrite) | `LastFM`: state, sign-in and sign-out, the sender thread, and calls to `pylast`. The only file that imports `pylast` or `keyring`. |
| `app/core/tracker.py` | Two additions, below. |
| `app/core/database.py`, migration `0004_unsent_scrobbles.sql` | The table: add, read the oldest 50 for a user, delete by id, delete by user, delete all. |
| `app/core/controller.py` | Every write to that table. These post no `DatabaseUpdate`, as with `record_listening`, because no table shows them. |
| `app/ui/main.py` | Passes tracker events to last.fm. |
| `app/ui/components/options.py` | The row in section 3. |
| `app/core/orchestrator.py`, `messages.py` | A new app message for state changes that start on the sender thread: notify, and refresh the row if it is mounted. `AppReset` signs out before it resets the library. |
| `main.py` | Creates `self.lf`. |

### Tracker
- `PlayCounted` gains `started`, the monotonic time at which that pass first played. `MainScreen` turns it into Unix time: `time() - (monotonic() - started)`. The tracker keeps its single clock.
- A new event, `Started(song_id)`, is returned on the first tick of each pass that is playing. It drives now playing, so `SongPlayer.play_song` doesn't change, which also avoids a conflict with the queue work.

### Flow
1. `track_playback` runs on the UI thread. For `Started` it hands `self.now_playing` to `LastFM`, which only puts it on a queue.
2. For `PlayCounted` it takes the same `Song` snapshot and saves the scrobble in a thread worker through `LibraryController`. This is separate from the local play count, so one failing doesn't stop the other. It then wakes the sender. If the database is locked, as it is for the whole of a library import, the worker keeps trying until the save works or the app quits. (call) Quitting during an import can therefore lose a play counted during it.
3. The sender sends the latest now playing, then the waiting plays, oldest first, up to 50 per request.
4. It deletes plays only after last.fm answers. If the database is locked at that moment, it retries the delete and sends nothing until it works, because sending again would repeat plays on the profile.

A crash, or a timeout after last.fm accepted a batch, can send plays again with the same start time. This is accepted. Whether last.fm drops such repeats was not verified.

Two copies of the app running on the same data folder, such as two browser sessions of `textual serve`, can also send the same play twice. This is accepted too. (call)

Quitting never waits for the sender. It is a daemon thread, and unsent plays stay in the table.

### Table
`unsent_scrobbles`: `id`, `username`, `artist`, `title`, `album`, `album_artist`, `track_number`, `duration`, `started_at`.

`username` is what keeps accounts apart: the sender reads only the signed-in user's rows, so a play saved by a worker that was still running during a sign-out can't reach the next account. Signing in deletes every other user's rows. The table has no link to `songs`. It isn't in `_purge_database`'s list, so Purge keeps it, and Reset clears it explicitly.

### Credentials
- **API key and secret:** `LASTFM_API_KEY` and `LASTFM_API_SECRET`, from the environment or from `.env` in the folder TUIMusic is started from, next to `config.toml`. The environment wins. Read with `dotenv_values`, so nothing else in `.env` enters the process environment. Each user supplies their own (owner).
- **Session key:** in the system keychain through `keyring` (owner), stored under the last.fm username. A run in a temp folder has no username, so it can't touch the real entry.
- **Username:** `online.last_fm_user` in `config.toml`, default `""`. The state follows from the two: no username is signed out, a username with a session key is signed in, and a username without one is expired. A missing API key overrides all three on screen but changes nothing stored. "API key refused" is held in memory only, so a relaunch tries again.
- Any keychain error counts as "no key" when reading and as "could not save" when writing. It never stops the app. The keychain is read off the UI thread.

### Log safety
`pylast` logs every response at debug level, including the one holding the session key, and `httpx` logs each request at info level. `main.py` sets both loggers, and `httpcore`, to `WARNING`, next to the existing `urllib3` line. `apply_log_level` changes only the root logger, so they stay quiet when the user picks Debug.

### pylast
`scrobble_many` throws away last.fm's answer, so ignored plays would be invisible. The batch goes through `pylast._Request("track.scrobble")` instead, which returns the response. That class is private: `pylast` stays pinned to 7.1.0, and one test checks that the class and its behaviour still exist. Everything else uses `pylast`'s public calls.

### Dependencies
Add pinned `python-dotenv` and `keyring` to `requirements.txt`. `keyring` brings five more packages on Windows.

## 6. Tests

No test may reach last.fm or the real keychain. `LastFM` takes its network and keychain as injectable parameters, as `RichPresence` does with its connection, and an automatic fixture makes any real use fail.

- **Unit:** eligibility, field clean-up, every row of the answer table, retry timing; tracker `started` and `Started` for a new song, a pause, a seek back, a loop and a restored paused song.
- **Integration:** migration 0004 on an existing database; order and batches over 50; plays surviving a restart; each row of the switch and sign-out table; two users never mixing; startup with no `.env`, no key and a failing keychain; each state of the settings row; Reset; no session key in the log at Debug.
- **Existing tests that change on purpose:** `test_settings_hides_the_controls_no_feature_reads` and `test_online_switches_start_off_and_save` say the switch is absent. Tracker tests that compare whole event lists gain `Started`. `HarnessApp`, `SetupApp` and the startup tests need a fake `lf`. Tests that pin the schema version move to 4.
- **Real app:** `verify-tui-music` with last.fm stubbed in its `drive.py`. Then the owner signs in and scrobbles one song online and one offline.
- **Formal:** a Hypothesis state machine over the real delivery code (owner). It checks that accounts never mix, nothing is lost or repeated, order holds, off means off, refusals stop, and the backlog always empties.
- Run `verify-library-sync` because a migration is added, and `security-review` before the PR.

## 7. Docs to update
`CONFIGURATION.md`, `INSTALLATION.md` (getting an API key, `.env`), `SCHEMA.md`, `CHANGELOG.md`, `ROADMAP.md`, and the online section of `CLAUDE.md`.

## 8. Left to the builder
Names, method signatures, styling of the row, the wording of notifications, and how the sender thread waits and wakes.

## 9. Before release
- The old API key and secret stay in the git history. The owner confirmed on 2026-12-31 that they were rotated.
- The owner can delete `LASTFM_USERNAME` and `LASTFM_PASSWORD` from `.env`. Nothing reads them.
