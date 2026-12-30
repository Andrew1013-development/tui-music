# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

### Added
- Plain lyrics from LRCLIB show in the lyrics view when a song has no synced lyrics. They aren't highlighted as the song plays, since they have no timing. Lines such as "[Chorus]" show as written.
- Database upgrades: schema changes ship as numbered migrations, and `database.db` is backed up to `database.db.bak-v<version>` before each upgrade.
- Statistics shows your total listening time: wall-clock time spent playing, so pauses and seeks add nothing. It counts from this version on; earlier listening isn't known.
- First setup's Playback and Online pages have real controls, the same ones as Settings. Each online service stays off until you turn it on.
- First setup asks what to do when the library already has songs: keep them and add new files (the default), or replace them with the chosen folder.
- The setup scanning page shows how many songs, albums and artists were imported.
- Documentation: `INSTALLATION.md`, `CONFIGURATION.md` and `KEYBOARD_SHORTCUTS.md`.
- Shuffle works. With `F4` on, `F2` picks the next song from the listed songs by the algorithm chosen in Settings: Balanced (each artist's songs spread evenly), True Random or Never repeat. `F1` steps back through what played.
- A song that plays to its end starts the next one, as `F2` does. With shuffle off, playback stops after the last song; with loop on, the song repeats.
- TUIMusic can open on the song and position you quit on (Remember) and carry on playing it (Resume).

### Changed
- A play counts once you have listened to half a song or 4 minutes of it, whichever comes first, instead of when you select it. Songs of 30 seconds or less count when they finish. Completions are counted too.
- Albums are identified by name and album artist, so two artists' "Greatest Hits" are two albums.
- Song tables keep your place when they refresh.
- Settings' Update runs in the background, like Import, so the app stays responsive.
- Reset asks for confirmation, then opens first setup straight away instead of quitting. It also stops the song that was playing.
- Startup and quitting no longer wait 2.5 s each.
- Setup counts the music folder when you reach the scanning page, in the background, instead of walking `~/Music` as soon as setup opens.
- Setup's tips describe TUIMusic. `/` shows or hides them wherever focus is, except in a text box, where it types a slash. `escape` hides them.
- Settings has one Playback section, with the startup choices in it.
- Loop is applied to the player when TUIMusic starts, not only shown.
- The logging level chosen in Settings applies to `tuimusic.log` at once and at every launch.
- Large libraries stay responsive. The song list draws only the rows on screen, so scrolling and searching 10,000 songs take about as long as 2,000.
- The search runs once you stop typing for 150 ms, in the background, so typing no longer freezes the screen.
- While a song plays, the screen is redrawn only when the time or the progress bar moves: about 4 times a second instead of 60.
- The Albums tab is built the first time you open it, with one widget per album, instead of at startup.
- Once the library is loaded, the garbage collector no longer pauses the app for a tenth of a second or more while you scroll.
- A click on the highlighted song plays it, whichever column you click. The song list keeps its scroll position when the library refreshes.
- Scrolling the song list reuses the rows it has already drawn, and the playing time no longer makes the whole screen lay out again every second, so scrolling is smoother, most of all while a song plays.
- `tuimusic.log` is written at INFO unless you choose another level, and no longer records every lyric line or, at DEBUG, every web request's connection.
- Switching tabs is quicker. The key bar at the bottom is rebuilt only when the keys it shows change, instead of every time focus moves, and each tab except Albums is laid out once at startup, so its first visit costs no more than a later one.
- Moving through the Albums grid with the arrow keys scrolls at once instead of smoothly, so holding a key no longer leaves the view trailing the focused album.

### Removed
- Setup and Settings no longer offer the last.fm switch or the library update at startup, which did nothing yet. Their `config.toml` keys stay.

### Fixed
- Playing a song whose file is missing no longer crashes.
- Playing a song, or opening its Properties, after an Update removed it but before the list caught up says the song is no longer in the library, instead of crashing.
- The Albums tab shows every album whole, five to a row, and scrolls. With many albums the rows shared the page's height, so each album got one line or none. Long names end in "…", so the artist and year still show.
- A lyrics request to LRCLIB gives up after 5 seconds to connect or 10 to answer, instead of waiting forever on a server that stops responding. The lyrics view then says no lyrics were found.
- The Discord Rich Presence and LRCLIB switches in Settings are respected. With them off, nothing connects to Discord and nothing is sent to lrclib.net. Turning Rich Presence on or off takes effect at once; the lyrics switch applies from the next song.
- Discord Rich Presence updates only when playback changes (a new song, pause, resume, seek, loop or end), at most once every 4 s, instead of about 60 times a second. A pause now shows as paused, and the progress bar follows seeks.
- Playlist durations add up song lengths.
- A new playlist shows in the sidebar at once, and edits and added songs show in the open playlist.
- Renaming a playlist to a taken name shows an error and changes nothing.
- Reset no longer crashes.
- A missing, empty, partial or corrupt `config.toml` no longer stops TUIMusic from starting. A corrupt one is kept as `config.toml.bad-<date>-<time>`, and saving can no longer leave a half-written file.
- A library folder with non-ASCII characters (such as `D:/Música`) no longer breaks `config.toml` on Windows.
- Setup's music and animation stop when setup finishes, instead of playing on behind the app.
- An error during setup's import is shown, and you can try again, instead of the app closing.
- A folder with no music files is explained in setup, which can then be finished with an empty library.
- Going back in setup and picking another folder no longer shows the old folder's count.
- Typing only `-` or `+` in a step box no longer crashes Settings.
- Update no longer removes songs with uppercase extensions, and files with dots in their names are now imported.
- A file with no extension, or a truncated FLAC, no longer stops an import or update.
- Titles, artists and albums with square brackets, such as "[Live] Glass", show the brackets in the song list, search results and the Albums tab.
- Pressing `m` in an empty song list, or moving to the Albums tab with an empty library, no longer crashes.
- A logging level in `config.toml` that isn't a real level logs at INFO instead of DEBUG.

## v0.0.1-10-??? - 2026-10-15

### Added

### Changed

### Deprecated

### Removed

### Fixed

### Security (in case of vulnerabilities)