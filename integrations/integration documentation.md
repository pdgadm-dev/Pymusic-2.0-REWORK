# PyMusic Integrations

PyMusic automatically discovers, configures, and loads integrations placed in subfolders under `integrations/`.

## Folder Structure

Each integration must live in its own directory with an `integration.py` entry point:

```text
integrations/
├── integration_base.py
├── config.json                # Auto-generated persistent config
├── streamlabs/
│   ├── integration.py
│   ├── server.py
│   ├── overlay.html
│   └── assets/
└── obs_overlay/
    ├── integration.py
    ├── server.py
    ├── overlay.html
    └── assets/
```

Directories starting with `.` as well as `__pycache__` and `.git` are ignored.

## Built-in Overlays

| Integration | Default Port | URL |
| :--- | :--- | :--- |
| Streamlabs Overlay | `8766` | `http://localhost:8766/` |
| OBS Now Playing Overlay | `8767` | `http://localhost:8767/` |

Ports and custom settings persist in `integrations/config.json`. You can manage them from the PyMusic CLI:

```text
integrations
integrations enable <folder_name>
integrations disable <folder_name>
integrations set <folder_name> port 9000
```

## Creating an Integration

### 1. Metadata (`META`)
Define a `META` dictionary in `integration.py`:

```python
META = {
    "name": "My Integration",
    "version": "1.0.0",
    "author": "Your Name",
    "description": "Short description of what it does.",
    "enabled": True,
    "capabilities": ["events"],
}
```

### 2. Lifecycle Hooks

All lifecycle hooks are optional, though `initialize` is typically used to register event handlers:

- `initialize(pymusic_api, integration_manager, meta)` — Called once when the integration is first loaded.
- `on_load(pymusic_api, integration_manager, meta)` — Called after `initialize` and whenever the integration is re-enabled.
- `on_unload(pymusic_api, integration_manager, meta)` — Called when disabled or when PyMusic exits.
- `on_config_changed(new_config, pymusic_api, integration_manager)` — Called when settings are updated via `integrations set`.

### 3. Available Events

Register handlers using `integration_manager.register_event_handler(event_type, handler, integration_name=meta.name, priority=100)`:

| Event | Triggered When |
| :--- | :--- |
| `song_changed` | A new song starts playing |
| `playlist_changed` | A different playlist is loaded |
| `playback_started` | Playback begins |
| `playback_stopped` | Playback is stopped |
| `playback_paused` | Playback is paused |
| `playback_resumed` | Playback resumes from pause |
| `volume_changed` | Volume is adjusted |
| `download_completed` | One or more tracks finish downloading |

### 4. `PyMusicAPI` Reference

The thread-safe `pymusic_api` object provides read and control methods:

**State Properties & Getters**
- `song_id`, `song_title`, `song_duration`
- `playlist_id`, `playlist_name`
- `volume` (`0.0` to `1.0`)
- `is_playing`, `is_paused`
- `get_snapshot()` — Returns a dictionary of current playback state and queue.
- `get_all_playlists()` — Returns all playlists from `Lists/`.
- `get_all_songs()` — Returns all song metadata from `Songs/metadata.json`.
- `get_integration_config(name)` — Reads saved config for an integration.

**Control Methods**
- `play_song(song_id)` / `play_playlist(playlist_id)`
- `next_song()` / `pause()` / `resume()` / `stop()`
- `set_volume(volume_0_to_1)`
- `download(target)` — Triggers a smart download.

## Minimal Example

```python
META = {
    "name": "Now Playing Logger",
    "version": "1.0.0",
    "author": "PyMusic",
    "description": "Prints the current song whenever it changes.",
    "enabled": True,
    "capabilities": ["events"],
}


def initialize(pymusic_api, integration_manager, meta):
    def on_song(data=None):
        print(f"[NowPlaying] {pymusic_api.song_title}")

    integration_manager.register_event_handler(
        "song_changed",
        on_song,
        integration_name=meta.name,
    )
```
