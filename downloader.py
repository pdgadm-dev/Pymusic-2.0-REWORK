import difflib
import os
import re
import subprocess
from typing import Any, Dict, List, Optional
import json
from urllib.parse import parse_qs, urlparse
from config import AUDIO_QUALITY_KBPS, COOKIES_PATH, YTDLP_EXE_PATH

try:
    import yt_dlp
    HAS_YTDLP_LIB = True
except ImportError:
    HAS_YTDLP_LIB = False


class SmartDownloader:
    def __init__(self, songs_dir: str, spotify_client: Any = None):
        self.songs_dir = songs_dir
        self.spotify = spotify_client
        self.exe_path = YTDLP_EXE_PATH if os.path.exists(YTDLP_EXE_PATH) else None
        self._active_proc: Optional[subprocess.Popen] = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        if self._active_proc and self._active_proc.poll() is None:
            try:
                self._active_proc.terminate()
            except Exception:
                pass

    @staticmethod
    def detect_source(target: str) -> str:
        t = target.strip().lower()
        if "open.spotify.com/" in t or t.startswith("spotify:"):
            return "spotify"
        if "youtube.com/" in t or "youtu.be/" in t or "music.youtube.com/" in t:
            return "youtube"
        return "query"

    @staticmethod
    def has_playlist(target: str) -> bool:
        t = target.strip()
        lower = t.lower()
        if "open.spotify.com/playlist/" in lower or lower.startswith("spotify:playlist:"):
            return True
        if "open.spotify.com/album/" in lower or lower.startswith("spotify:album:"):
            return True
        try:
            parsed = urlparse(t)
            qs = parse_qs(parsed.query)
            if "list" in qs and qs["list"]:
                return True
            if "/playlist" in parsed.path.lower():
                return True
        except Exception:
            pass
        return False


    def resolve_spotify_collection(self, url: str) -> Dict[str, Any]:
        """Returns {'title': str, 'is_collection': bool, 'items': [{'title': ..., 'query': ...}]}."""
        if not self.spotify:
            raise RuntimeError("Spotify client is not configured in config.py.")

        clean = url.split("?")[0]
        if "/track/" in clean:
            track_id = clean.split("/track/")[1].split("/")[0]
            track = self.spotify.track(track_id)
            item = self._track_to_item(track)
            return {"title": item["title"], "is_collection": False, "items": [item]}

        if "/album/" in clean:
            album_id = clean.split("/album/")[1].split("/")[0]
            album = self.spotify.album(album_id)
            album_name = album.get("name", "Spotify Album")
            items = [self._track_to_item(t, album_name) for t in album["tracks"]["items"]]
            return {"title": f"Spotify - {album_name}", "is_collection": True, "items": items}

        if "/playlist/" in clean:
            playlist_id = clean.split("/playlist/")[1].split("/")[0]
            meta = self.spotify.playlist(playlist_id, fields="name")
            playlist_name = meta.get("name", "Spotify Playlist")
            results = self.spotify.playlist_items(playlist_id)
            items = []
            while results:
                for entry in results.get("items", []):
                    track = entry.get("track")
                    if track:
                        items.append(self._track_to_item(track))
                results = self.spotify.next(results) if results.get("next") else None
            return {"title": f"Spotify - {playlist_name}", "is_collection": True, "items": items}

        raise ValueError(f"Unsupported Spotify URL: {url}")


    def extract_youtube_playlist(self, url: str) -> Dict[str, Any]:
        """Extracts playlist title and video entries using yt-dlp.exe or yt_dlp."""
        if self.exe_path:
            cmd = [self.exe_path, "--flat-playlist", "--dump-single-json", url]
            if os.path.exists(COOKIES_PATH):
                cmd += ["--cookies", COOKIES_PATH]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout)
                entries = []
                for e in data.get("entries") or []:
                    if not e:
                        continue
                    vid = e.get("id")
                    entry_url = e.get("webpage_url") or e.get("url")
                    if entry_url and not entry_url.startswith("http") and vid:
                        entry_url = f"https://www.youtube.com/watch?v={vid}"
                    if entry_url:
                        entries.append({"title": e.get("title") or vid or "YouTube Track", "url": entry_url})
                return {
                    "title": data.get("title") or "YouTube Playlist",
                    "entries": entries,
                }

        if not HAS_YTDLP_LIB:
            return {"title": "YouTube Playlist", "entries": []}

        opts = {"quiet": True, "no_warnings": True, "extract_flat": True}
        if os.path.exists(COOKIES_PATH):
            opts["cookiefile"] = COOKIES_PATH
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False) or {}
        entries = []
        for e in info.get("entries") or []:
            if not e:
                continue
            vid = e.get("id")
            entry_url = e.get("webpage_url") or (f"https://www.youtube.com/watch?v={vid}" if vid else e.get("url"))
            if entry_url:
                entries.append({"title": e.get("title") or vid or "YouTube Track", "url": entry_url})
        return {"title": info.get("title") or "YouTube Playlist", "entries": entries}

    @staticmethod
    def detect_source(target: str) -> str:
        t = target.strip().lower()
        if "open.spotify.com/" in t or t.startswith("spotify:"):
            return "spotify"
        if "youtube.com/" in t or "youtu.be/" in t or "music.youtube.com/" in t:
            return "youtube"
        return "query"

    @staticmethod
    def _clean_text(text: str) -> str:
        text = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", text)
        return re.sub(r"\s+", " ", text).strip()

    @classmethod
    def _score_candidate(cls, expected: str, title: str, duration: Optional[int]) -> float:
        if duration and duration > 900:
            return -1.0
        exp = cls._clean_text(expected).lower()
        res = cls._clean_text(title).lower()
        ratio = difflib.SequenceMatcher(None, exp, res).ratio()
        for bad in ("podcast", "interview", "reaction", "10 hours", "loop"):
            if bad in res and bad not in exp:
                ratio -= 0.35
        return ratio

    def resolve_spotify(self, url: str) -> List[Dict[str, str]]:
        """Converts Spotify track/album/playlist URLs into YouTube search queries."""
        if not self.spotify:
            raise RuntimeError("Spotify client is not configured in config.py.")

        clean = url.split("?")[0]
        if "/track/" in clean:
            track_id = clean.split("/track/")[1].split("/")[0]
            t = self.spotify.track(track_id)
            return [self._track_to_item(t)]

        if "/album/" in clean:
            album_id = clean.split("/album/")[1].split("/")[0]
            album = self.spotify.album(album_id)
            album_name = album.get("name", "")
            return [self._track_to_item(t, album_name) for t in album["tracks"]["items"]]

        if "/playlist/" in clean:
            playlist_id = clean.split("/playlist/")[1].split("/")[0]
            results = self.spotify.playlist_items(playlist_id)
            items = []
            while results:
                for entry in results.get("items", []):
                    track = entry.get("track")
                    if track:
                        items.append(self._track_to_item(track))
                results = self.spotify.next(results) if results.get("next") else None
            return items

        raise ValueError(f"Unsupported Spotify URL: {url}")

    @staticmethod
    def _track_to_item(track: Dict[str, Any], fallback_album: str = "") -> Dict[str, str]:
        name = track.get("name", "Unknown")
        artists = ", ".join(a["name"] for a in track.get("artists", []))
        album = track.get("album", {}).get("name", fallback_album)
        title = f"{artists} - {name}".strip(" -")
        query = f"ytsearch5:{name} {artists} {album} official audio".strip()
        return {"title": title, "query": query}

    def search_best_youtube_url(self, query: str, expected_title: str) -> Optional[str]:
        search_expr = query if query.startswith("ytsearch") else f"ytsearch5:{query}"
        if self.exe_path:
            cmd = [self.exe_path, "--dump-json", "--flat-playlist", "--no-playlist", search_expr]
            if os.path.exists(COOKIES_PATH):
                cmd += ["--cookies", COOKIES_PATH]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
            if proc.returncode != 0:
                return None
            import json
            best_url, best_score = None, -1.0
            for line in proc.stdout.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except Exception:
                    continue
                url = data.get("webpage_url") or data.get("url")
                if url and not url.startswith("http"):
                    url = f"https://www.youtube.com/watch?v={data.get('id', url)}"
                score = self._score_candidate(expected_title, data.get("title", ""), data.get("duration"))
                if score > best_score and url:
                    best_score, best_url = score, url
            return best_url

        if not HAS_YTDLP_LIB:
            return None
        opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "noplaylist": True}
        if os.path.exists(COOKIES_PATH):
            opts["cookiefile"] = COOKIES_PATH
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(search_expr, download=False)
            entries = info.get("entries") or []
            best_url, best_score = None, -1.0
            for e in entries:
                if not e:
                    continue
                vid = e.get("id")
                url = e.get("webpage_url") or (f"https://www.youtube.com/watch?v={vid}" if vid else None)
                score = self._score_candidate(expected_title, e.get("title", ""), e.get("duration"))
                if score > best_score and url:
                    best_score, best_url = score, url
            return best_url

    def download_audio(self, url_or_query: str, output_base_path: str, expected_title: str = "") -> Optional[str]:
        """Downloads audio as MP3 to `<output_base_path>.mp3`. Returns final path or None."""
        self._cancelled = False
        target_url = url_or_query
        if not url_or_query.startswith("http"):
            target_url = self.search_best_youtube_url(url_or_query, expected_title or url_or_query)
            if not target_url:
                return None

        out_template = f"{output_base_path}.%(ext)s"
        final_mp3 = f"{output_base_path}.mp3"

        if self.exe_path:
            cmd = [
                self.exe_path,
                "-x",
                "--audio-format", "mp3",
                "--audio-quality", AUDIO_QUALITY_KBPS,
                "--no-playlist",
                "-o", out_template,
                target_url,
            ]
            if os.path.exists(COOKIES_PATH):
                cmd += ["--cookies", COOKIES_PATH]
            self._active_proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in self._active_proc.stdout or []:
                if self._cancelled:
                    break
                if "[download]" in line and "%" in line:
                    print(f"\r{line.strip()}", end="", flush=True)
            rc = self._active_proc.wait()
            self._active_proc = None
            print()
            if self._cancelled or rc != 0:
                if os.path.exists(final_mp3):
                    os.remove(final_mp3)
                return None
            return final_mp3 if os.path.exists(final_mp3) else self._find_any_output(output_base_path)

        if not HAS_YTDLP_LIB:
            raise RuntimeError("Neither yt-dlp.exe in root nor yt_dlp Python package is available.")

        opts = {
            "format": "bestaudio/best",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "outtmpl": out_template,
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": AUDIO_QUALITY_KBPS,
            }],
        }
        if os.path.exists(COOKIES_PATH):
            opts["cookiefile"] = COOKIES_PATH
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target_url, download=True)
            if self._cancelled:
                return None
            if os.path.exists(final_mp3):
                return final_mp3
            return self._find_any_output(output_base_path) or (info.get("title") and final_mp3)

    @staticmethod
    def _find_any_output(output_base_path: str) -> Optional[str]:
        directory = os.path.dirname(output_base_path)
        prefix = os.path.basename(output_base_path)
        for name in os.listdir(directory):
            if name.startswith(prefix + "."):
                return os.path.join(directory, name)
        return None
