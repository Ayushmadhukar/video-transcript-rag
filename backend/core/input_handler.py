import os
import re
import uuid
import shutil
import hashlib
import logging
import tempfile
import subprocess
from urllib.parse import urlparse
from typing import Tuple, Optional
import yt_dlp

logger = logging.getLogger(__name__)

TEMP_DIR = os.path.join(tempfile.gettempdir(), "video_transcript_rag")


def ensure_temp_dir() -> str:
    os.makedirs(TEMP_DIR, exist_ok=True)
    return TEMP_DIR


def get_ffmpeg_executable() -> str:
    ffmpeg_exe = shutil.which("ffmpeg")
    if ffmpeg_exe:
        return ffmpeg_exe
    common_paths = [
        r"C:\ffmpeg\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe"
    ]
    for path in common_paths:
        if os.path.isfile(path):
            return path
    raise FileNotFoundError(
        "FFmpeg executable not found. Install FFmpeg and ensure it is on your PATH. "
        "Windows install instructions: https://ffmpeg.org/download.html#build-windows"
    )


def is_url(input_source: str) -> bool:
    try:
        result = urlparse(input_source.strip())
        return result.scheme in ["http", "https"] and result.netloc != ""
    except Exception:
        return False


def clean_title(title: str) -> str:
    if not title:
        return "Untitled Video"
    base = os.path.splitext(os.path.basename(title))[0]
    if base.lower().startswith("temp_"):
        base = base[5:]
    base = re.sub(r"[_\-]+", " ", base).strip()
    return base or "Untitled Video"


def compute_file_hash(file_path: str) -> str:
    """Computes SHA-256 fingerprint for a local media file."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return f"local_{hasher.hexdigest()}"


def compute_url_id(url: str) -> str:
    """Returns a deterministic video_id for any URL without hitting the network."""
    normalized = url.strip()
    yt_id = extract_youtube_id_from_url(normalized)
    if yt_id:
        return f"youtube_{yt_id}"
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
    return f"url_{digest}"


def extract_youtube_id_from_url(url: str) -> Optional[str]:
    """Extracts 11-character YouTube video ID from various YouTube URL formats."""
    patterns = [
        r"(?:v=|\/embed\/|\/v\/|youtu\.be\/|\/shorts\/)([0-9A-Za-z_-]{11})",
        r"^([0-9A-Za-z_-]{11})$"
    ]
    for pattern in patterns:
        match = re.search(pattern, url.strip())
        if match:
            return match.group(1)
    return None


def get_youtube_video_info(url: str) -> Tuple[str, str]:
    """
    Fast extraction of video ID and Title without downloading audio/video.
    Falls back to a deterministic URL hash for non-YouTube URLs so deduplication works.
    """
    video_id = compute_url_id(url)
    title = "YouTube Video" if video_id.startswith("youtube_") else clean_title(urlparse(url).path) or "Web Media"
    ydl_opts = {
        "extractor_args": {"youtube": {"player_client": ["android", "ios", "web"]}},
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 15,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            yt_id = info.get("id")
            if yt_id:
                prefix = "youtube_" if "youtube" in (info.get("extractor_key") or "").lower() else "url_"
                video_id = f"{prefix}{yt_id}"
            title = info.get("title") or title
    except Exception as e:
        logger.warning(f"Fast URL info check encountered warning for '{url}': {e}")

    return video_id, title


def _cleanup_matching_temp(base_path: str):
    for ext in [".mp3", ".m4a", ".wav", ".webm", ".mp4", ".opus", ".ogg", ".part", ".ytdl"]:
        candidate = base_path + ext
        if os.path.exists(candidate):
            try:
                os.remove(candidate)
            except Exception as e:
                logger.warning(f"Could not clean up partial temp file '{candidate}': {e}")


def convert_video_to_audio(video_path: str) -> str:
    logger.info(f"Converting video '{video_path}' to audio...")
    ffmpeg_executable = get_ffmpeg_executable()
    temp_dir = ensure_temp_dir()
    uid = uuid.uuid4().hex[:8]
    audio_path = os.path.join(temp_dir, f"temp_audio_{uid}.mp3")

    command = [
        ffmpeg_executable,
        "-i", video_path,
        "-vn",
        "-ab", "192k",
        "-ar", "44100",
        "-y",
        audio_path
    ]

    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        if os.path.exists(audio_path):
            try:
                os.remove(audio_path)
            except Exception:
                pass
        raise RuntimeError(f"FFmpeg failed: {result.stderr}")

    return audio_path


def download_audio_from_url(url: str) -> Tuple[str, str, str]:
    """
    Downloads audio for a verified non-duplicate media URL.
    Returns (audio_path, video_title, video_id).
    """
    logger.info(f"Downloading audio from URL: {url}...")
    temp_dir = ensure_temp_dir()
    uid = uuid.uuid4().hex[:8]
    base_path = os.path.join(temp_dir, f"temp_yt_{uid}")
    outtmpl = f"{base_path}.%(ext)s"
    expected_mp3 = f"{base_path}.mp3"

    ydl_opts = {
        "format": "ba/b[height<=360]/18/best",
        "outtmpl": outtmpl,
        "extractor_args": {"youtube": {"player_client": ["android", "ios", "web"]}},
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
        "quiet": True,
        "noplaylist": True,
        "no_warnings": True,
        "socket_timeout": 30,
        "retries": 3,
    }
    try:
        ffmpeg_dir = os.path.dirname(get_ffmpeg_executable())
        if os.path.isdir(ffmpeg_dir):
            ydl_opts["ffmpeg_location"] = ffmpeg_dir
    except FileNotFoundError:
        pass

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            raw_title = info.get("title") or "YouTube Video"
            yt_id = info.get("id")
            if yt_id:
                prefix = "youtube_" if "youtube" in (info.get("extractor_key") or "").lower() else "url_"
                video_id = f"{prefix}{yt_id}"
            else:
                video_id = compute_url_id(url)

        if os.path.exists(expected_mp3):
            return expected_mp3, raw_title, video_id

        for ext in [".mp3", ".m4a", ".wav", ".webm", ".mp4", ".opus", ".ogg"]:
            candidate = base_path + ext
            if os.path.exists(candidate):
                return candidate, raw_title, video_id

        raise FileNotFoundError(f"Audio extraction file not found for URL: {url}")
    except Exception as e:
        _cleanup_matching_temp(base_path)
        logger.error(f"Media download failed for '{url}': {e}", exc_info=True)
        raise RuntimeError(f"Download failed: {str(e)}") from e


def handle_input(input_source: str, file_hash: Optional[str] = None) -> Tuple[str, str, str, bool]:
    """
    Handles any input source (URL or local media path).
    Returns (audio_path, video_title, video_id, is_temp).
    """
    input_source = input_source.strip()
    if is_url(input_source):
        audio_path, title, video_id = download_audio_from_url(input_source)
        return audio_path, title, video_id, True

    if not os.path.isfile(input_source):
        raise FileNotFoundError(f"Local media file not found: '{input_source}'")

    input_lower = input_source.lower()
    local_title = clean_title(input_source)
    video_id = file_hash or compute_file_hash(input_source)

    audio_extensions = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".oga", ".opus")
    if input_lower.endswith(audio_extensions):
        return input_source, local_title, video_id, False

    video_extensions = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".mpeg", ".mpg", ".m4v", ".flv", ".3gp")
    if input_lower.endswith(video_extensions):
        audio_path = convert_video_to_audio(input_source)
        return audio_path, local_title, video_id, True

    raise ValueError(
        f"Unsupported input format for '{input_source}'. "
        f"Supported audio: {', '.join(audio_extensions)}. "
        f"Supported video: {', '.join(video_extensions)}"
    )
