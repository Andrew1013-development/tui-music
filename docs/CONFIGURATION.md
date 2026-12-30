# Configuration

TUIMusic keeps its settings in `config.toml`, in the folder it runs from (see [INSTALLATION.md](INSTALLATION.md)). First setup and the Settings tab write it for you: every change is saved at once. You can also edit it by hand while the app is closed.

## Keys

| Section | Key | Default | Meaning |
|---|---|---|---|
| `startup` | `first_start` | `true` | Open first setup at the next launch. Finishing setup sets it to `false`; Reset sets it back to `true`. |
| `startup` | `remember` | `true` | On quit, keep the song that is playing and its position (in `session`). At the next launch that song is back in the now-playing bar at that position, with the cursor on its row. Off: quitting forgets it, and launch starts with nothing loaded. Volume, loop and shuffle are kept either way. |
| `startup` | `resume` | `true` | With `remember` on, the remembered song starts playing at launch. Off: it waits, paused, for `space`. Greyed out while `remember` is off. A restored song counts no play by itself: only the listening after launch counts. |
| `library` | `path` | `~/Music` | The music folder. Subfolders are included. |
| `library` | `update` | `0` | Not offered and not used yet: update the library with **Update** in Settings. |
| `playback` | `volume` | `100` | Volume, 0 to 100. |
| `playback` | `volume_interval` | `5` | Volume step for `-` and `+`, 1 to 50. |
| `playback` | `playback_interval` | `10` | Seconds skipped by rewind (`1`) and fast forward (`2`), 1 to 60. |
| `playback` | `loop` | `false` | Loop the current song (`F3`): a song that ends plays again instead of the next one. Applied at launch. |
| `playback` | `shuffle` | `false` | Shuffle (`F4`). On: `F2` picks the next song from the songs list (a search narrows it) by `shuffle_algorithm`, and `F1` steps back through the songs played. Off: `F2` and `F1` move one row. A song that ends starts the next one as `F2` would (unless `loop` is on): with shuffle on, playback goes on until you stop it; with shuffle off, it stops after the last row of the songs list. |
| `playback` | `shuffle_algorithm` | `0` | How shuffle picks. `0` Balanced: every song once before any repeats, with each artist's songs spread evenly through the pass. `1` True Random: any song every time, so one can repeat at once. `2` Never repeat: every song once before any repeats, in plain random order. |
| `online` | `rich_presence` | `false` | Show the current song on your Discord profile. Off means nothing connects to Discord. |
| `online` | `lrc` | `false` | Download lyrics from lrclib.net. Off means nothing is sent there. Applies from the next song. |
| `online` | `last_fm` | `false` | Not offered and not used yet: there is no last.fm feature. |
| `debug` | `logging_level` | `20` | Log level for `tuimusic.log` (Python levels: `10` debug, `20` info, `30` warning, `40` error, `50` critical). Applied at launch, once `config.toml` is read, and at once when changed in Settings. A value that is not a level means `20` (info), with a warning in the log. |
| `appearance` | `color_scheme` | `0` | `0` dark, `1` light. |
| `appearance` | `theme` | `textual-dark` | The Textual theme. An unknown name is ignored at startup. |
| `build` | `version`, `revision`, `number`, `flag` | | The version shown on the About page. Do not edit. |
| `session` | `song_id`, `position` | `0`, `0.0` | Written on quit for `remember`: the song's library id (`0` for none) and the position in seconds. Reset clears them. |

## A damaged or old config file

TUIMusic never refuses to start because of `config.toml`:

- **Missing or empty:** a new file with the defaults is written, and first setup opens.
- **Missing keys or sections** (for example, a file from an older version): the missing ones are added with their defaults. Every value already in the file is kept.
- **A section that is not a table:** it is replaced with the defaults.
- **Unreadable** (not valid TOML): the file is renamed to `config.toml.bad-<date>-<time>` and replaced with the defaults, so first setup opens. The renamed file keeps the original bytes.
- **Saved by an older version in your system's encoding** (Windows code pages): it is read in that encoding and rewritten as UTF-8, so non-ASCII folder names such as `D:/Música` survive.

Saving writes a temporary file and then swaps it in, so a crash or a full disk during a save leaves the previous file intact.

## Reset

**Settings → Reset** asks first. Confirming deletes every song, playlist and play count from the library, restores every default above (except `build`), forgets the remembered song, and opens first setup straight away. Your music files are not touched.
