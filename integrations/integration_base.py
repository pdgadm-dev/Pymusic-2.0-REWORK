import importlib.util
import json
import os
import sys
import threading
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INTEGRATIONS_DIR = os.path.join(BASE_DIR, "integrations")

EVENTS = (
    "song_changed",
    "playlist_changed",
    "playback_started",
    "playback_stopped",
    "playback_paused",
    "playback_resumed",
    "volume_changed",
    "download_completed",
)


@dataclass
class IntegrationMeta:
    name: str
    version: str = "1.0.0"
    author: str = "Unknown"
    description: str = ""
    enabled: bool = True
    capabilities: List[str] = field(default_factory=list)
    config: Dict[str, Any] = field(default_factory=dict)


class PyMusicAPI:
    """Thread-safe API exposed to integrations."""

    def __init__(self, music_player: Any, manager: "IntegrationManager"):
        self._player = music_player
        self._manager = manager
        self._lock = threading.Lock()

    # --- State getters ---
    @property
    def song_id(self) -> Optional[str]:
        with self._lock:
            return self._player.current_song_id

    @property
    def song_title(self) -> str:
        with self._lock:
            return self._player.current_song_title or "Nothing playing"

    @property
    def song_duration(self) -> int:
        with self._lock:
            return int(self._player.current_song_duration or 0)

    @property
    def playlist_id(self) -> Optional[str]:
        with self._lock:
            return self._player.current_playlist_id

    @property
    def playlist_name(self) -> Optional[str]:
        with self._lock:
            return self._player.current_playlist_name

    @property
    def volume(self) -> float:
        with self._lock:
            return float(self._player.volume)

    @property
    def is_playing(self) -> bool:
        with self._lock:
            return bool(self._player.is_playing and not self._player.is_paused)

    @property
    def is_paused(self) -> bool:
        with self._lock:
            return bool(self._player.is_paused)

    def get_snapshot(self) -> Dict[str, Any]:
        return {
            "song_id": self.song_id,
            "song_title": self.song_title,
            "song_duration": self.song_duration,
            "playlist_id": self.playlist_id,
            "playlist_name": self.playlist_name,
            "volume": self.volume,
            "is_playing": self.is_playing,
            "is_paused": self.is_paused,
            "queue": list(self._player.current_playlist),
        }

    def get_all_playlists(self) -> Dict[str, Dict[str, Any]]:
        return self._player.load_all_playlists()

    def get_all_songs(self) -> Dict[str, Any]:
        return self._player.load_song_metadata()

    # --- Playback controls ---
    def play_song(self, song_id: str) -> bool:
        return self._player.play_song(song_id)

    def play_playlist(self, playlist_id: str) -> bool:
        return self._player.play_playlist(playlist_id)

    def next_song(self) -> bool:
        return self._player.play_next_song()

    def pause(self) -> bool:
        if self.is_playing:
            return self._player.toggle_pause()
        return False

    def resume(self) -> bool:
        if self.is_paused:
            return self._player.toggle_pause()
        return False

    def stop(self) -> bool:
        return self._player.stop_playback()

    def set_volume(self, volume_0_to_1: float) -> bool:
        return self._player.set_volume(str(volume_0_to_1 * 100))

    def download(self, target: str) -> List[str]:
        return self._player.download_smart(target)

    def get_integration_config(self, integration_name: str) -> Dict[str, Any]:
        return self._manager.get_config(integration_name)


class IntegrationManager:
    """Discovers, configures, loads, and dispatches events to integrations."""

    def __init__(self, music_player: Any, config_path: Optional[str] = None):
        self._player = music_player
        self._config_path = config_path or os.path.join(INTEGRATIONS_DIR, "config.json")
        self._configs: Dict[str, Dict[str, Any]] = self._load_configs()
        self._integrations: Dict[str, Dict[str, Any]] = {}
        self._event_handlers: Dict[str, List[Dict[str, Any]]] = {e: [] for e in EVENTS}
        self._api = PyMusicAPI(music_player, self)

    @property
    def api(self) -> PyMusicAPI:
        return self._api

    def _load_configs(self) -> Dict[str, Dict[str, Any]]:
        if os.path.exists(self._config_path):
            try:
                with open(self._config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def _save_configs(self) -> None:
        os.makedirs(os.path.dirname(self._config_path), exist_ok=True)
        with open(self._config_path, "w", encoding="utf-8") as f:
            json.dump(self._configs, f, indent=2)

    def get_config(self, name: str) -> Dict[str, Any]:
        return dict(self._configs.get(name, {}))

    def update_config(self, name: str, values: Dict[str, Any]) -> None:
        merged = {**self._configs.get(name, {}), **values}
        self._configs[name] = merged
        self._save_configs()
        entry = self._integrations.get(name)
        if entry and hasattr(entry["module"], "on_config_changed"):
            entry["module"].on_config_changed(merged, self._api, self)

    def register_event_handler(
        self,
        event_type: str,
        handler: Callable[..., Any],
        integration_name: str = "global",
        priority: int = 100,
    ) -> None:
        if event_type not in self._event_handlers:
            raise ValueError(f"Unknown event type: {event_type}")
        self._event_handlers[event_type].append({
            "integration": integration_name,
            "priority": priority,
            "handler": handler,
        })
        self._event_handlers[event_type].sort(key=lambda x: x["priority"])

    def trigger_event(self, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
        data = payload or {}
        for item in self._event_handlers.get(event_type, []):
            name = item["integration"]
            entry = self._integrations.get(name)
            if entry and not entry["meta"].enabled:
                continue
            try:
                item["handler"](data)
            except TypeError:
                item["handler"]()
            except Exception as e:
                print(f"[Integration:{name}] Error on '{event_type}': {e}")

    def load_integrations(self, ignore_dirs: Optional[set] = None) -> None:
        ignore = {"__pycache__", ".git"} | (ignore_dirs or set())
        if not os.path.isdir(INTEGRATIONS_DIR):
            return

        for folder in sorted(os.listdir(INTEGRATIONS_DIR)):
            if folder.startswith(".") or folder in ignore:
                continue
            folder_path = os.path.join(INTEGRATIONS_DIR, folder)
            entry_file = os.path.join(folder_path, "integration.py")
            if not (os.path.isdir(folder_path) and os.path.isfile(entry_file)):
                continue

            saved_cfg = self._configs.get(folder, {})
            if saved_cfg.get("enabled") is False:
                continue

            try:
                mod_name = f"pymusic_integration_{folder}"
                spec = importlib.util.spec_from_file_location(mod_name, entry_file)
                if not spec or not spec.loader:
                    continue
                module = importlib.util.module_from_spec(spec)
                if folder_path not in sys.path:
                    sys.path.insert(0, folder_path)
                spec.loader.exec_module(module)

                raw_meta = getattr(module, "META", {})
                meta = IntegrationMeta(
                    name=raw_meta.get("name", folder),
                    version=raw_meta.get("version", "1.0.0"),
                    author=raw_meta.get("author", "Unknown"),
                    description=raw_meta.get("description", ""),
                    enabled=saved_cfg.get("enabled", raw_meta.get("enabled", True)),
                    capabilities=list(raw_meta.get("capabilities", [])),
                    config=saved_cfg,
                )

                if hasattr(module, "initialize"):
                    module.initialize(self._api, self, meta)
                if hasattr(module, "on_load"):
                    module.on_load(self._api, self, meta)

                self._integrations[folder] = {
                    "meta": meta,
                    "module": module,
                    "path": folder_path,
                }
                print(f"✓ Integration loaded: {meta.name} v{meta.version}")
            except Exception as e:
                print(f"⚠ Failed to load integration '{folder}': {e}")
                traceback.print_exc()

    def set_enabled(self, folder: str, enabled: bool) -> bool:
        entry = self._integrations.get(folder)
        if not entry:
            return False
        entry["meta"].enabled = enabled
        self.update_config(folder, {"enabled": enabled})
        hook = "on_load" if enabled else "on_unload"
        if hasattr(entry["module"], hook):
            getattr(entry["module"], hook)(self._api, self, entry["meta"])
        return True

    def unload_all(self) -> None:
        for folder, entry in list(self._integrations.items()):
            if hasattr(entry["module"], "on_unload"):
                try:
                    entry["module"].on_unload(self._api, self, entry["meta"])
                except Exception:
                    pass
        self._integrations.clear()
