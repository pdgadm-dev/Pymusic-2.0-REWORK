# PyMusic

A lightweight, local CLI music player built with Python and `pygame`. It manages local MP3 libraries and playlists, supports smart downloading from YouTube and Spotify (resolving Spotify metadata to YouTube via `yt-dlp`), includes Discord Rich Presence, and provides an extensible event-driven integration system.

## Features

- **Smart Downloader:** Single `download` / `paste` command that auto-detects YouTube URLs, YouTube playlists, Spotify tracks/albums/playlists, or plain search queries and downloads them as MP3 via `yt-dlp.exe` (or the `yt-dlp` Python package fallback).
- **Playlist Management:** Create, edit (`add`, `remove`, `move`, `dedupe`, `clear`), merge, rename, inspect, verify integrity (`check`), and delete playlists.
- **Local Import:** Import individual audio files, entire folders, or `.zip` archives (`.mp3`, `.wav`, `.ogg`, `.flac`, `.m4a`, `.aac`, `.wma`, `.opus`, `.webm`), automatically converting non-MP3 formats with `ffmpeg`.
- **Playback Controls:** Play full playlists or individual songs, pause/resume, skip, stop, adjust volume (`0–100`), and switch audio output devices.
- **Stats & Discord RPC:** Tracks usage statistics in `user_stats.json` and updates Discord Rich Presence in the background.
- **Extensible Integrations:** Automatically discovers and loads plugins from `integrations/` with a thread-safe API, persistent config, and lifecycle hooks. (the integration system comes with 2 pre-made integrations, unzip them to activate them)

## Project Structure

```text
project_root/
├── setup.bat                  # Automated Windows setup (venv, deps, yt-dlp.exe)
├── requirements.txt           # Python dependencies
├── config.py                  # Credentials, audio defaults, paths
├── main.py                    # MusicPlayer core & CLI
├── downloader.py              # SmartDownloader (YouTube / Spotify -> yt-dlp)
├── user_stats.py              # Usage statistics tracking
├── yt-dlp.exe                 # Downloaded by setup.bat (optional fallback to lib)
├── integrations/
│   ├── integration_base.py    # IntegrationManager, PyMusicAPI, IntegrationMeta
│   ├── integration documentation.md              # Integration developer documentation
│   ├── streamlabs/            # Full overlay (default port 8766)
│   └── obs_overlay/           # Slide-in OBS overlay (default port 8767)
├── Lists/                     # JSON playlists (1L.json, 2L.json, ...)
└── Songs/                     # MP3 files, counter.json, metadata.json
```

## Setup

### Automatic (Windows)
Run `setup.bat` in the project root. It will:
1. Locate Python (`py` or `python`).
2. Create a virtual environment in `venv/`.
3. Install dependencies from `requirements.txt`.
4. Download the latest `yt-dlp.exe` into the project root.

### Manual
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### Requirements
- **Python 3.9+**
- **FFmpeg** installed in your system `PATH` (or `ffmpeg.exe` / `ffprobe.exe` placed in the project root) for MP3 extraction and audio conversion.
  - Windows: `winget install Gyan.FFmpeg`
- **Spotify API Credentials (optional):** Only needed if you want to download Spotify tracks, albums, or playlists. Set `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` in `config.py` or as environment variables.

## Usage

Start the player:
```bash
venv\Scripts\python.exe main.py
```

### Common Commands

| Command | Alias | Description |
| :--- | :--- | :--- |
| `download <url\|query> [--name "Name"] [--single]` | `d` | Smart download from YouTube, Spotify, or search query |
| `paste [--name "Name"] [--single]` | `pa` | Smart download URL from clipboard |
| `cancel` | `c` | Cancel active download |
| `import <path>` | `adf` | Import audio file, folder, or `.zip` |
| `create <name> [song_ids...]` | `cl` | Create a new playlist |
| `edit <id> <add\|remove\|move\|dedupe\|clear> [args...]` | `e` | Edit an existing playlist |
| `merge <id1> <id2> [...] [--name "Name"] [--dups]` | `m` | Merge multiple playlists into a new one |
| `rename_list <id> <new_name>` | `rl` | Rename a playlist |
| `check <id>` | `ch` | Verify all songs in a playlist exist |
| `delete <id> <password>` | `del` | Delete a song or playlist |
| `lists` / `showlist <id>` | `l` / `sl` | List playlists or show playlist contents |
| `songs` / `rename_song <id> <new_name>` | `sh` / `rs` | List or rename songs |
| `play <list_id>` / `play_song <song_id>` | `pl` / `ps` | Play a playlist or single song |
| `next` / `pause` / `resume` / `stop` | `n` / — / — / `s` | Playback controls |
| `volume <0-100>` | `v` | Set playback volume |
| `output <device\|default>` | `co` | Change audio output device |
| `integrations [enable\|disable\|set <name> <k> <v>]` | — | Manage loaded integrations and settings |
| `stats` / `help` / `exit` | — / `h` / — | View stats, show help, or quit |

## Integrations

PyMusic includes an event-driven plugin system. See [integrations/integrations documentation.md](integrations/integrations documentation.md) for how to configure existing overlays or build your own integration.
