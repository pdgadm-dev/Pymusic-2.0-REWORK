import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Spotify credentials (used only to resolve track/album/playlist metadata -> YouTube search)
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID", "PUT YOUR SPOTIFY CLIENT ID HERE")
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET", "PUT YOUR SPOTIFY CLIENT SECRET HERE")

# Audio & playback
DEFAULT_VOLUME = 0.8          # pygame mixer expects 0.0 to 1.0
AUDIO_QUALITY_KBPS = "192"
ADMIN_PASSWORD = os.getenv("PYMUSIC_ADMIN_PASSWORD", "admin")

# Discord Rich Presence
DISCORD_CLIENT_ID = "1492995111682834646"
DISCORD_UPDATE_INTERVAL = 15

# Paths
SONGS_DIR = os.path.join(BASE_DIR, "Songs")
LISTS_DIR = os.path.join(BASE_DIR, "Lists")
INTEGRATIONS_DIR = os.path.join(BASE_DIR, "integrations")
YTDLP_EXE_PATH = os.path.join(BASE_DIR, "yt-dlp.exe")
COOKIES_PATH = os.path.join(BASE_DIR, "cookies.txt")
