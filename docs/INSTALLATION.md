# Installation

TUIMusic needs Python 3.14 and a terminal. It runs on Windows, Linux and macOS.

```powershell
git clone https://github.com/Andrew1013-development/tui-music.git
cd tui-music
pip install -r requirements.txt
textual run main.py
```

`textual serve main.py` serves it in a browser instead.

## The installation folder

The folder you cloned into is TUIMusic's installation folder. Besides the program, it holds the runtime files TUIMusic creates there:

| File | What it holds |
|---|---|
| `config.toml` | Your settings. See [CONFIGURATION.md](CONFIGURATION.md). |
| `database.db` | Your library: songs, albums, artists, playlists, play counts and listening time. |
| `database.db.bak-v<n>` | A copy made before a database upgrade. |
| `tuimusic.log` | The log. |

**Always start TUIMusic from its installation folder.** It opens these files in the folder it is started from. Started from anywhere else, it finds no settings and no library there, so it opens first setup and creates a new, empty set of files in that folder. Your real library is untouched, back in the installation folder.

To back up or move TUIMusic, copy the whole folder, including these files. To start over, use **Settings → Reset**, or delete `config.toml` and `database.db` while the app is closed.

## First launch

The first launch opens first setup, seven pages:

1. **Welcome.**
2. **Appearance:** pick a theme. It changes straight away.
3. **Music library:** type the folder that holds your music and press Enter, or choose **Browse**. Subfolders are included.
4. **Playback:** defaults are selected. Most people can press **Next**.
5. **Online:** LRCLIB lyrics, Discord Rich Presence and last.fm. Each stays off until you turn it on.
6. **Scanning:** TUIMusic counts the music files in the folder, then **Start scanning** imports them. It reads `.mp3`, `.flac`, `.aac` and `.wav` files, and never moves or changes them. A folder with no music can be skipped; import it later from Settings. If the library already has songs (from an earlier setup), choose to keep them and add new files, or to replace them with this folder.
7. **Finished:** **Start using TUIMusic** opens the app.

Press `/` to show or hide a page's tip, and `m` to mute the setup music. In a text box, such as the music folder's path, these keys type instead. Quitting before the last page opens first setup again at the next launch.
