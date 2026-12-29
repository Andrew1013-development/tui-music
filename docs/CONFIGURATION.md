# Configuration

TUIMusic keeps its settings in `config.toml`, in the folder it runs from (see [INSTALLATION.md](INSTALLATION.md)). First setup and the Settings tab write it for you: every change is saved at once. You can also edit it by hand while the app is closed.

## Keys

| Section | Key | Default | Meaning |
|---|---|---|---|
| `startup` | `first_start` | `true` | Open first setup at the next launch. Finishing setup sets it to `false`; Reset sets it back to `true`. |
| `startup` | `remember` | `true` | Remember the playback state from the previous session. Saved, not used yet. |
| `startup` | `resume` | `true` | Resume playback from the previous session. Saved, not used yet. |
| `library` | `path` | `~/Music` | The music folder. Subfolders are included. |
| `library` | `update` | `0` | When to update the library: `0` on startup, `1` on an interval, `2` manually. Saved, not used yet: use **Update** in Settings. |
| `playback` | `volume` | `100` | Volume, 0 to 100. |
| `playback` | `volume_interval` | `5` | Volume step for `-` and `+`, 1 to 50. |
| `playback` | `playback_interval` | `10` | Seconds skipped by rewind (`1`) and fast forward (`2`), 1 to 60. |
| `playback` | `loop` | `false` | Loop the current song (`F3`). |
| `playback` | `shuffle` | `false` | Shuffle (`F4`). |
| `playback` | `shuffle_algorithm` | `0` | `0` Balanced, `1` True Random, `2` Never repeat. Saved, not used yet. |
| `online` | `rich_presence` | `false` | Show the current song on your Discord profile. Off means nothing connects to Discord. |
| `online` | `lrc` | `false` | Download lyrics from lrclib.net. Off means nothing is sent there. Applies from the next song. |
| `online` | `last_fm` | `false` | last.fm artist information. Saved, not used yet. |
| `debug` | `logging_level` | `20` | Log level for `tuimusic.log` (Python levels: `10` debug, `20` info, `30` warning). Saved, not applied yet. |
| `appearance` | `color_scheme` | `0` | `0` dark, `1` light. |
| `appearance` | `theme` | `textual-dark` | The Textual theme. An unknown name is ignored at startup. |
| `build` | `version`, `revision`, `number`, `flag` | | The version shown on the About page. Do not edit. |

## A damaged or old config file

TUIMusic never refuses to start because of `config.toml`:

- **Missing or empty:** a new file with the defaults is written, and first setup opens.
- **Missing keys or sections** (for example, a file from an older version): the missing ones are added with their defaults. Every value already in the file is kept.
- **A section that is not a table:** it is replaced with the defaults.
- **Unreadable** (not valid TOML): the file is renamed to `config.toml.bad-<date>-<time>` and replaced with the defaults, so first setup opens. The renamed file keeps the original bytes.
- **Saved by an older version in your system's encoding** (Windows code pages): it is read in that encoding and rewritten as UTF-8, so non-ASCII folder names such as `D:/Música` survive.

Saving writes a temporary file and then swaps it in, so a crash or a full disk during a save leaves the previous file intact.

## Reset

**Settings → Reset** asks first. Confirming deletes every song, playlist and play count from the library, restores every default above (except `build`), and opens first setup straight away. Your music files are not touched.
