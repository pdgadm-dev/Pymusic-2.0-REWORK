import json
import os
import time
from typing import Any, Dict


class UserStats:
    def __init__(self, stats_file: str = "user_stats.json"):
        self.stats_file = stats_file
        self.stats = self._load_stats()

    def _load_stats(self) -> Dict[str, Any]:
        defaults = {
            "songs_played": 0,
            "songs_skipped": 0,
            "playlists_created": 0,
            "playlists_merged": 0,
            "playlists_deleted": 0,
            "songs_downloaded": 0,
            "songs_imported": 0,
            "songs_deleted": 0,
            "total_play_time": 0,
            "first_run": int(time.time()),
            "last_updated": int(time.time()),
        }
        if os.path.exists(self.stats_file):
            try:
                with open(self.stats_file, "r", encoding="utf-8") as f:
                    return {**defaults, **json.load(f)}
            except Exception:
                pass
        return defaults

    def _save_stats(self) -> None:
        self.stats["last_updated"] = int(time.time())
        try:
            with open(self.stats_file, "w", encoding="utf-8") as f:
                json.dump(self.stats, f, indent=2)
        except Exception as e:
            print(f"Error saving stats: {e}")

    def increment(self, key: str, amount: int = 1) -> None:
        if key in self.stats and isinstance(self.stats[key], (int, float)):
            self.stats[key] += amount
            self._save_stats()

    def get_formatted_stats(self) -> str:
        s = self.stats
        days = max(1.0, (time.time() - s["first_run"]) / 86400)
        return (
            "\nUser Statistics\n"
            "───────────────────────────\n"
            f"Played songs:      {s['songs_played']}\n"
            f"Skipped songs:     {s['songs_skipped']}\n"
            f"Downloaded songs:  {s['songs_downloaded']}\n"
            f"Imported songs:    {s['songs_imported']}\n"
            f"Deleted songs:     {s['songs_deleted']}\n"
            f"Playlists created: {s['playlists_created']}\n"
            f"Playlists merged:  {s['playlists_merged']}\n"
            f"Playlists deleted: {s['playlists_deleted']}\n"
            f"Total play time:   {self._fmt_time(s['total_play_time'])}\n"
            f"Songs / day:       {s['songs_played'] / days:.1f}\n"
            "───────────────────────────\n"
            f"Last update: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(s['last_updated']))}\n"
        )

    @staticmethod
    def _fmt_time(seconds: int) -> str:
        h, rem = divmod(int(seconds), 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"
