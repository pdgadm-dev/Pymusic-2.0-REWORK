import json
import os
import random
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from typing import Dict, List, Optional

import pygame
import pyperclip
from pypresence import Presence
from spotipy import Spotify
from spotipy.oauth2 import SpotifyClientCredentials

from config import (
    ADMIN_PASSWORD,
    DEFAULT_VOLUME,
    DISCORD_CLIENT_ID,
    DISCORD_UPDATE_INTERVAL,
    LISTS_DIR,
    SONGS_DIR,
    SPOTIFY_CLIENT_ID,
    SPOTIFY_CLIENT_SECRET,
)
from downloader import SmartDownloader
from integrations.integration_base import IntegrationManager
from user_stats import UserStats

AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".wma", ".opus", ".webm"}


class MusicPlayer:
    # ------------------------------------------------------------------
    # 1. Initialization & Audio
    # ------------------------------------------------------------------
    def __init__(self):
        os.makedirs(SONGS_DIR, exist_ok=True)
        os.makedirs(LISTS_DIR, exist_ok=True)

        self.stats = UserStats()
        self.spotify = self._init_spotify()
        self.downloader = SmartDownloader(SONGS_DIR, self.spotify)
        self.integration_manager: Optional[IntegrationManager] = None

        self.audio_device = self._load_audio_device()
        self.volume = max(0.0, min(1.0, float(DEFAULT_VOLUME)))
        self._init_mixer(self.audio_device)

        self.current_playlist: List[str] = []
        self.current_playlist_id: Optional[str] = None
        self.current_playlist_name: Optional[str] = None
        self.current_song_id: Optional[str] = None
        self.current_song_title: Optional[str] = None
        self.current_song_duration: int = 0
        self.played_songs = set()

        self.is_playing = False
        self.is_paused = False
        self.downloading = False
        self._watch_thread: Optional[threading.Thread] = None
        self._play_lock = threading.Lock()

        self.counter_path = os.path.join(SONGS_DIR, "counter.json")
        self.metadata_path = os.path.join(SONGS_DIR, "metadata.json")
        self.counter = self._load_counter()

        self.commands = {
            "download": self.cmd_download, "d": self.cmd_download,
            "paste": self.cmd_paste, "pa": self.cmd_paste,
            "cancel": self.cmd_cancel, "c": self.cmd_cancel,
            "import": self.cmd_import, "adf": self.cmd_import,
            "create": self.cmd_create_list, "cl": self.cmd_create_list,
            "edit": self.cmd_edit_list, "e": self.cmd_edit_list,
            "merge": self.cmd_merge_lists, "m": self.cmd_merge_lists,
            "rename_list": self.cmd_rename_list, "rl": self.cmd_rename_list,
            "check": self.cmd_check_list, "ch": self.cmd_check_list,
            "delete": self.cmd_delete, "del": self.cmd_delete,
            "lists": self.cmd_lists, "l": self.cmd_lists,
            "showlist": self.cmd_show_list, "sl": self.cmd_show_list,
            "songs": self.cmd_songs, "sh": self.cmd_songs,
            "rename_song": self.cmd_rename_song, "rs": self.cmd_rename_song,
            "play": self.cmd_play_list, "pl": self.cmd_play_list,
            "play_song": self.cmd_play_song, "ps": self.cmd_play_song,
            "next": self.cmd_next, "n": self.cmd_next, "pass": self.cmd_next,
            "pause": self.cmd_toggle_pause,
            "resume": self.cmd_resume,
            "stop": self.cmd_stop, "s": self.cmd_stop,
            "volume": self.cmd_volume, "v": self.cmd_volume,
            "output": self.cmd_output, "co": self.cmd_output,
            "integrations": self.cmd_integrations,
            "stats": self.cmd_stats,
            "help": self.cmd_help, "h": self.cmd_help,
        }

    def _init_spotify(self) -> Optional[Spotify]:
        if "PUT YOUR SPOTIFY" in SPOTIFY_CLIENT_ID:
            return None
        try:
            return Spotify(auth_manager=SpotifyClientCredentials(SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET))
        except Exception:
            return None

    def _audio_cfg_path(self) -> str:
        return os.path.join(SONGS_DIR, "..", "audio_config.json")

    def _load_audio_device(self) -> Optional[str]:
        path = self._audio_cfg_path()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f).get("audio_device")
            except Exception:
                pass
        return None

    def _save_audio_device(self, device: Optional[str]) -> None:
        with open(self._audio_cfg_path(), "w", encoding="utf-8") as f:
            json.dump({"audio_device": device}, f, indent=2)

    def _init_mixer(self, device: Optional[str]) -> None:
        if pygame.mixer.get_init():
            pygame.mixer.quit()
        if device:
            try:
                pygame.mixer.init(devicename=device)
            except Exception as e:
                print(f"⚠ Audio device '{device}' failed ({e}), using default.")
                pygame.mixer.init()
                device = None
        else:
            pygame.mixer.init()
        self.audio_device = device
        pygame.mixer.music.set_volume(self.volume)

    # ------------------------------------------------------------------
    # 2. Song Library & Metadata
    # ------------------------------------------------------------------
    def _load_counter(self) -> Dict[str, int]:
        if os.path.exists(self.counter_path):
            try:
                with open(self.counter_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"next_id": 1}

    def next_song_id(self) -> str:
        sid = str(self.counter["next_id"])
        self.counter["next_id"] += 1
        with open(self.counter_path, "w", encoding="utf-8") as f:
            json.dump(self.counter, f, indent=2)
        return sid

    def load_song_metadata(self) -> Dict[str, Dict[str, str]]:
        if os.path.exists(self.metadata_path):
            try:
                with open(self.metadata_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def save_song_metadata(self, song_id: str, title: str) -> None:
        meta = self.load_song_metadata()
        meta[str(song_id)] = {
            "title": title,
            "added_date": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        with open(self.metadata_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

    def get_song_title(self, song_id: str) -> str:
        return self.load_song_metadata().get(str(song_id), {}).get("title", f"Song {song_id}")

    def song_path(self, song_id: str) -> str:
        return os.path.join(SONGS_DIR, f"{song_id}.mp3")

    # ------------------------------------------------------------------
    # 3. List Management
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_list_id(list_id: str) -> str:
        clean = list_id.strip().upper()
        return clean if clean.endswith("L") else f"{clean}L"

    def _list_path(self, list_id: str) -> str:
        return os.path.join(LISTS_DIR, f"{self._normalize_list_id(list_id)}.json")

    def _next_list_id(self) -> str:
        existing = [f[:-5] for f in os.listdir(LISTS_DIR) if f.endswith(".json")]
        nums = [int(x[:-1]) for x in existing if x[:-1].isdigit()]
        return f"{(max(nums) + 1) if nums else 1}L"

    def load_all_playlists(self) -> Dict[str, Dict]:
        result = {}
        for fname in sorted(os.listdir(LISTS_DIR)):
            if fname.endswith(".json"):
                lid = fname[:-5]
                with open(os.path.join(LISTS_DIR, fname), "r", encoding="utf-8") as f:
                    result[lid] = json.load(f)
        return result

    def create_playlist(self, name: str, song_ids: List[str]) -> str:
        lid = self._next_list_id()
        deduped = list(dict.fromkeys(str(s) for s in song_ids))
        data = {"name": name, "songs": deduped}
        with open(self._list_path(lid), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self.stats.increment("playlists_created")
        return lid

    def edit_playlist(self, list_id: str, action: str, song_ids: List[str]) -> bool:
        lid = self._normalize_list_id(list_id)
        path = self._list_path(lid)
        if not os.path.exists(path):
            print(f"Playlist {lid} not found.")
            return False

        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        songs = [str(s) for s in data.get("songs", [])]
        targets = [str(s) for s in song_ids]
        action = action.lower()

        if action == "add":
            for sid in targets:
                if os.path.exists(self.song_path(sid)) and sid not in songs:
                    songs.append(sid)
        elif action == "remove":
            remove_set = set(targets)
            songs = [s for s in songs if s not in remove_set]
        elif action == "dedupe":
            songs = list(dict.fromkeys(songs))
        elif action == "clear":
            songs = []
        elif action == "move" and len(targets) == 2:
            src, dst = targets
            if src in songs and dst in songs:
                songs.remove(src)
                songs.insert(songs.index(dst), src)
        else:
            print("Actions: add <ids...> | remove <ids...> | move <src_id> <dst_id> | dedupe | clear")
            return False

        data["songs"] = songs
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"✓ Updated {lid} ({data['name']}): {len(songs)} songs.")
        return True

    def merge_playlists(self, source_ids: List[str], new_name: Optional[str] = None, keep_duplicates: bool = False) -> Optional[str]:
        merged_songs: List[str] = []
        names: List[str] = []
        for raw_id in source_ids:
            lid = self._normalize_list_id(raw_id)
            path = self._list_path(lid)
            if not os.path.exists(path):
                print(f"⚠ Skipping missing list: {lid}")
                continue
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            names.append(data.get("name", lid))
            merged_songs.extend(str(s) for s in data.get("songs", []))

        if not names:
            print("No valid source lists to merge.")
            return None

        if not keep_duplicates:
            merged_songs = list(dict.fromkeys(merged_songs))

        final_name = new_name or " + ".join(names)
        new_id = self.create_playlist(final_name, merged_songs)
        self.stats.increment("playlists_merged")
        print(f"✓ Merged into {new_id} ('{final_name}') with {len(merged_songs)} songs.")
        return new_id

    # ------------------------------------------------------------------
    # 4. Downloads & Import
    # ------------------------------------------------------------------
    def download_smart(
        self,
        target: str,
        list_name: Optional[str] = None,
        single_only: bool = False,
    ) -> List[str]:
        """Downloads a single track, search query, or full YouTube/Spotify playlist and creates a list."""
        self.downloading = True
        self.downloader._cancelled = False
        created_ids: List[str] = []

        try:
            source = self.downloader.detect_source(target)
            is_playlist = (not single_only) and self.downloader.has_playlist(target)

            if source == "spotify":
                bundle = self.downloader.resolve_spotify_collection(target)
                items = bundle["items"]
                if single_only and items:
                    items = items[:1]

                print(f"Downloading {len(items)} track(s) from Spotify: {bundle['title']}")
                for idx, item in enumerate(items, 1):
                    if self.downloader._cancelled:
                        print("Download cancelled.")
                        break
                    print(f"[{idx}/{len(items)}] {item['title']}")
                    sid = self._download_one(item["query"], item["title"])
                    if sid:
                        created_ids.append(sid)

                if created_ids and (list_name or (bundle["is_collection"] and not single_only)):
                    final_name = list_name or bundle["title"]
                    lid = self.create_playlist(final_name, created_ids)
                    print(f"✓ Created list {lid} ('{final_name}') with {len(created_ids)} songs.")

            elif source == "youtube" and is_playlist:
                playlist = self.downloader.extract_youtube_playlist(target)
                entries = playlist["entries"]
                title = playlist["title"]

                if not entries:
                    print("No entries found in YouTube playlist; falling back to single download.")
                    sid = self._download_one(target, "")
                    if sid:
                        created_ids.append(sid)
                else:
                    print(f"Downloading {len(entries)} track(s) from YouTube playlist: {title}")
                    for idx, entry in enumerate(entries, 1):
                        if self.downloader._cancelled:
                            print("Download cancelled.")
                            break
                        print(f"[{idx}/{len(entries)}] {entry['title']}")
                        sid = self._download_one(entry["url"], entry["title"])
                        if sid:
                            created_ids.append(sid)

                    if created_ids:
                        final_name = list_name or f"YouTube - {title}"
                        lid = self.create_playlist(final_name, created_ids)
                        print(f"✓ Created list {lid} ('{final_name}') with {len(created_ids)} songs.")

            else:
                expected = "" if source == "youtube" else target
                sid = self._download_one(target, expected)
                if sid:
                    created_ids.append(sid)
                    if list_name:
                        lid = self.create_playlist(list_name, created_ids)
                        print(f"✓ Created list {lid} ('{list_name}') with 1 song.")

            if created_ids and self.integration_manager:
                self.integration_manager.trigger_event("download_completed", {"song_ids": created_ids})
            return created_ids
        finally:
            self.downloading = False

    @staticmethod
    def _parse_download_args(args: tuple) -> tuple[str, Optional[str], bool]:
        list_name: Optional[str] = None
        single_only = False
        parts: List[str] = []
        i = 0
        while i < len(args):
            token = args[i]
            if token in ("--name", "--list") and i + 1 < len(args):
                list_name = args[i + 1]
                i += 2
            elif token == "--single":
                single_only = True
                i += 1
            else:
                parts.append(token)
                i += 1
        return " ".join(parts).strip(), list_name, single_only

    def _download_one(self, url_or_query: str, title: str) -> Optional[str]:
        sid = self.next_song_id()
        out_base = os.path.join(SONGS_DIR, sid)
        result = self.downloader.download_audio(url_or_query, out_base, expected_title=title)
        if not result:
            return None
        final_mp3 = self.song_path(sid)
        if result != final_mp3 and os.path.exists(result):
            if self._convert_to_mp3(result, final_mp3):
                os.remove(result)
            else:
                os.replace(result, final_mp3)
        self.save_song_metadata(sid, title or f"Track {sid}")
        self.stats.increment("songs_downloaded")
        print(f"✓ Saved [{sid}] {title or sid}")
        return sid

    @staticmethod
    def _convert_to_mp3(src: str, dst: str) -> bool:
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-i", src, "-codec:a", "libmp3lame", "-qscale:a", "2", dst],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
            )
            return True
        except Exception:
            return False

    def import_path(self, path: str) -> List[str]:
        path = path.strip('"')
        if not os.path.exists(path):
            print(f"Path not found: {path}")
            return []
        if os.path.isfile(path) and path.lower().endswith(".zip"):
            temp_dir = tempfile.mkdtemp()
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    zf.extractall(temp_dir)
                return self._import_dir(temp_dir, os.path.splitext(os.path.basename(path))[0])
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)
        if os.path.isdir(path):
            return self._import_dir(path, os.path.basename(os.path.normpath(path)))
        sid = self._import_file(path)
        return [sid] if sid else []

    def _import_dir(self, folder: str, label: str) -> List[str]:
        ids = []
        for root, _, files in os.walk(folder):
            for name in sorted(files):
                if os.path.splitext(name)[1].lower() in AUDIO_EXTS:
                    sid = self._import_file(os.path.join(root, name))
                    if sid:
                        ids.append(sid)
        if len(ids) > 1:
            lid = self.create_playlist(f"Imported: {label}", ids)
            print(f"✓ Auto-created playlist {lid}")
        return ids

    def _import_file(self, src: str) -> Optional[str]:
        ext = os.path.splitext(src)[1].lower()
        if ext not in AUDIO_EXTS:
            return None
        sid = self.next_song_id()
        dst = self.song_path(sid)
        if ext == ".mp3":
            shutil.copy2(src, dst)
        elif not self._convert_to_mp3(src, dst):
            return None
        title = os.path.splitext(os.path.basename(src))[0]
        self.save_song_metadata(sid, title)
        self.stats.increment("songs_imported")
        return sid

    # ------------------------------------------------------------------
    # 5. Playback
    # ------------------------------------------------------------------
    def play_playlist(self, list_id: str) -> bool:
        lid = self._normalize_list_id(list_id)
        path = self._list_path(lid)
        if not os.path.exists(path):
            print(f"Playlist {lid} not found.")
            return False
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        with self._play_lock:
            self.current_playlist_id = lid
            self.current_playlist_name = data.get("name", lid)
            self.current_playlist = [str(s) for s in data.get("songs", [])]
            self.played_songs.clear()
            self.is_playing = True
            self.is_paused = False

        if self.integration_manager:
            self.integration_manager.trigger_event("playlist_changed", {"playlist_id": lid, "name": self.current_playlist_name})

        self.play_next_song()
        if not self._watch_thread or not self._watch_thread.is_alive():
            self._watch_thread = threading.Thread(target=self._watch_playback, daemon=True)
            self._watch_thread.start()
        return True

    def play_song(self, song_id: str) -> bool:
        path = self.song_path(str(song_id))
        if not os.path.exists(path):
            print(f"Song {song_id} not found.")
            return False
        with self._play_lock:
            self.current_playlist_id = None
            self.current_playlist_name = None
            self.is_playing = True
            self.is_paused = False
        return self._start_file(str(song_id), path)

    def play_next_song(self) -> bool:
        if not self.current_playlist:
            return False
        pool = [s for s in self.current_playlist if s not in self.played_songs]
        if not pool:
            self.played_songs.clear()
            pool = list(self.current_playlist)
        sid = random.choice(pool)
        self.played_songs.add(sid)
        return self._start_file(sid, self.song_path(sid))

    def _start_file(self, song_id: str, path: str) -> bool:
        try:
            pygame.mixer.music.stop()
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
            self.current_song_id = song_id
            self.current_song_title = self.get_song_title(song_id)
            self.current_song_duration = 0
            self.stats.increment("songs_played")
            print(f"\n▶ Playing [{song_id}] {self.current_song_title}")
            if self.integration_manager:
                self.integration_manager.trigger_event("song_changed", {"song_id": song_id, "title": self.current_song_title})
                self.integration_manager.trigger_event("playback_started", {"song_id": song_id})
            return True
        except Exception as e:
            print(f"Playback error: {e}")
            return False

    def _watch_playback(self) -> None:
        while self.is_playing:
            if not self.is_paused and self.current_playlist and not pygame.mixer.music.get_busy():
                self.play_next_song()
            time.sleep(1)

    def toggle_pause(self) -> bool:
        if not self.is_playing:
            return False
        if self.is_paused:
            pygame.mixer.music.unpause()
            self.is_paused = False
            if self.integration_manager:
                self.integration_manager.trigger_event("playback_resumed")
        else:
            pygame.mixer.music.pause()
            self.is_paused = True
            if self.integration_manager:
                self.integration_manager.trigger_event("playback_paused")
        return True

    def stop_playback(self) -> bool:
        self.is_playing = False
        self.is_paused = False
        pygame.mixer.music.stop()
        if self.integration_manager:
            self.integration_manager.trigger_event("playback_stopped")
        return True

    def set_volume(self, pct_str: str) -> bool:
        val = max(0.0, min(100.0, float(pct_str))) / 100.0
        self.volume = val
        pygame.mixer.music.set_volume(val)
        if self.integration_manager:
            self.integration_manager.trigger_event("volume_changed", {"volume": val})
        print(f"Volume: {int(val * 100)}%")
        return True

    # ------------------------------------------------------------------
    # 6. Integrations & Discord RPC
    # ------------------------------------------------------------------
    def start_background_services(self) -> None:
        self.integration_manager = IntegrationManager(self)
        self.integration_manager.load_integrations()
        threading.Thread(target=self._discord_rpc_loop, daemon=True).start()

    def _discord_rpc_loop(self) -> None:
        try:
            rpc = Presence(DISCORD_CLIENT_ID)
            rpc.connect()
            while True:
                state = f"Listening to {self.current_song_title}" if self.is_playing else "Idle"
                details = "Paused" if self.is_paused else (self.current_playlist_name or "PyMusic")
                rpc.update(state=state, details=details, large_image="logo", large_text="PyMusic")
                time.sleep(DISCORD_UPDATE_INTERVAL)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 7. CLI / Commands
    # ------------------------------------------------------------------
    def cmd_download(self, *args):
        target, list_name, single_only = self._parse_download_args(args)
        if not target:
            print("Usage: download <url|query> [--name \"List Name\"] [--single]")
            return
        self.download_smart(target, list_name=list_name, single_only=single_only)


    def cmd_paste(self, *args):
        _, list_name, single_only = self._parse_download_args(args)
        url = pyperclip.paste().strip()
        if not url:
            print("Clipboard is empty.")
            return
        print(f"Pasted: {url}")
        self.download_smart(url, list_name=list_name, single_only=single_only)

    def cmd_cancel(self, *_):
        self.downloader.cancel()
        print("Cancelling download...")

    def cmd_import(self, *args):
        target = " ".join(args) if args else input("Path (file/folder/zip): ")
        self.import_path(target)

    def cmd_create_list(self, name="", *song_ids):
        if not name:
            print("Usage: create <name> [song_ids...]")
            return
        lid = self.create_playlist(name, list(song_ids))
        print(f"✓ Created {lid}")

    def cmd_edit_list(self, list_id="", action="", *args):
        if not list_id or not action:
            print("Usage: edit <list_id> <add|remove|move|dedupe|clear> [args...]")
            return
        self.edit_playlist(list_id, action, list(args))

    def cmd_merge_lists(self, *args):
        if len(args) < 2:
            print("Usage: merge <id1> <id2> [id3...] [--name \"New Name\"] [--dups]")
            return
        keep_dups = "--dups" in args
        args_list = [a for a in args if a != "--dups"]
        name = None
        ids = []
        i = 0
        while i < len(args_list):
            if args_list[i] == "--name" and i + 1 < len(args_list):
                name = args_list[i + 1]
                i += 2
            else:
                ids.append(args_list[i])
                i += 1
        self.merge_playlists(ids, new_name=name, keep_duplicates=keep_dups)

    def cmd_rename_list(self, list_id="", *parts):
        if not list_id or not parts:
            return
        lid = self._normalize_list_id(list_id)
        path = self._list_path(lid)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data["name"] = " ".join(parts)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"✓ Renamed {lid} -> {data['name']}")

    def cmd_check_list(self, list_id=""):
        if not list_id:
            return
        lid = self._normalize_list_id(list_id)
        path = self._list_path(lid)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        missing = [s for s in data.get("songs", []) if not os.path.exists(self.song_path(s))]
        print(f"{lid}: {len(data.get('songs', []))} songs, {len(missing)} missing.")
        if missing and input("Remove missing? (y/n): ").lower() == "y":
            data["songs"] = [s for s in data["songs"] if s not in set(missing)]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)

    def cmd_delete(self, item_id="", password=""):
        if password != ADMIN_PASSWORD:
            print("Invalid admin password.")
            return
        if item_id.upper().endswith("L"):
            path = self._list_path(item_id)
            if os.path.exists(path):
                os.remove(path)
                self.stats.increment("playlists_deleted")
                print(f"✓ Deleted list {item_id}")
        else:
            path = self.song_path(item_id)
            if os.path.exists(path):
                os.remove(path)
                self.stats.increment("songs_deleted")
                print(f"✓ Deleted song {item_id}")

    def cmd_lists(self, *_):
        for lid, data in self.load_all_playlists().items():
            print(f"{lid}: {data.get('name')} ({len(data.get('songs', []))} songs)")

    def cmd_show_list(self, list_id=""):
        if not list_id:
            return
        lid = self._normalize_list_id(list_id)
        path = self._list_path(lid)
        if not os.path.exists(path):
            return
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        print(f"\n{lid} - {data.get('name')}")
        for idx, sid in enumerate(data.get("songs", []), 1):
            exists = "✓" if os.path.exists(self.song_path(sid)) else "✗"
            print(f"  {idx}. [{exists}] [{sid}] {self.get_song_title(sid)}")

    def cmd_songs(self, *_):
        meta = self.load_song_metadata()
        for fname in sorted(os.listdir(SONGS_DIR)):
            if fname.endswith(".mp3"):
                sid = fname[:-4]
                print(f"[{sid}] {meta.get(sid, {}).get('title', fname)}")

    def cmd_rename_song(self, song_id="", *parts):
        if song_id and parts:
            self.save_song_metadata(song_id, " ".join(parts))
            print(f"✓ Renamed song {song_id}")

    def cmd_play_list(self, list_id=""):
        if list_id:
            self.play_playlist(list_id)

    def cmd_play_song(self, song_id=""):
        if song_id:
            self.play_song(song_id)

    def cmd_next(self, *_):
        self.stats.increment("songs_skipped")
        self.play_next_song()

    def cmd_toggle_pause(self, *_):
        self.toggle_pause()

    def cmd_resume(self, *_):
        if self.is_paused:
            self.toggle_pause()

    def cmd_stop(self, *_):
        self.stop_playback()

    def cmd_volume(self, val="80"):
        self.set_volume(val)

    def cmd_output(self, *args):
        name = " ".join(args)
        device = None if name.lower() in ("", "default", "none") else name
        self._init_mixer(device)
        self._save_audio_device(device)
        print(f"✓ Output set to: {device or 'default'}")

    def cmd_integrations(self, action="", name="", *extra):
        mgr = self.integration_manager
        if not mgr:
            return
        if action == "enable" and name:
            mgr.set_enabled(name, True)
        elif action == "disable" and name:
            mgr.set_enabled(name, False)
        elif action == "set" and name and len(extra) >= 2:
            mgr.update_config(name, {extra[0]: " ".join(extra[1:])})
        else:
            for folder, entry in mgr._integrations.items():
                meta = entry["meta"]
                state = "ON" if meta.enabled else "OFF"
                print(f"  {folder}: {meta.name} v{meta.version} [{state}]")

    def cmd_stats(self, *_):
        print(self.stats.get_formatted_stats())

    def cmd_help(self, *_):
        print(
            "\nCommands:\n"
            "DOWNLOAD AND SONGS----------------------------------------\n"
            "  download / d <url|query>          Smart download (YouTube or Spotify -> yt-dlp)\n"
            "  paste / pa                        Download URL from clipboard\n"
            "  cancel / c                        Cancel active download\n"
            "  import / adf <path>               Import MP3/audio, folder, or ZIP\n"
            "MANAGE AND LISTS------------------------------------------\n"
            "  create / cl <name> [ids...]       Create playlist\n"
            "  edit / e <id> <add|remove|move|dedupe|clear> [args...]\n"
            "  merge / m <id1> <id2> [--name \"...\"] [--dups]\n"
            "  rename_list / rl <id> <name>      Rename playlist\n"
            "  check / ch <id>                   Verify missing MP3s\n"
            "  delete / del <id> <password>      Delete song or playlist\n"
            "INFORMATION------------------------------------------------\n"
            "  lists / l | showlist / sl <id>    List playlists or contents\n"
            "  songs / sh | rename_song / rs     List or rename songs\n"
            "REPRODUCTION-----------------------------------------------\n"
            "  play / pl <id> | play_song / ps <id>\n"
            "  next / n | pause | resume | stop / s\n"
            "  volume / v <0-100> | output / co <device|default>\n"
            "OTHERS-----------------------------------------------------\n"
            "  integrations [enable|disable|set <name> <k> <v>]\n"
            "  stats | help / h | exit\n"
        )

    def process_command(self, line: str) -> None:
        parts = shlex.split(line.strip())
        if not parts:
            return
        cmd, args = parts[0].lower(), parts[1:]
        handler = self.commands.get(cmd)
        if not handler:
            print(f"Unknown command: {cmd}")
            return
        handler(*args)


if __name__ == "__main__":
    player = MusicPlayer()
    player.start_background_services()
    print("PyMusic ready. Type 'help' for commands.")
    while True:
        try:
            raw = input("\nCommand > ")
            if raw.strip().lower() == "exit":
                player.stop_playback()
                if player.integration_manager:
                    player.integration_manager.unload_all()
                break
            player.process_command(raw)
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"Error: {e}")
