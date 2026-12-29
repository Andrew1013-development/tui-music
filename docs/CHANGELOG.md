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

### Fixed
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

## v0.0.1-10-??? - 2026-10-15

### Added

### Changed

### Deprecated

### Removed

### Fixed

### Security (in case of vulnerabilities)