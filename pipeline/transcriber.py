"""Transcribe Turkish audio using faster-whisper."""

import os
import subprocess
from pathlib import Path
from typing import Callable, Optional
from faster_whisper import WhisperModel

# Determine the best device automatically
import torch

AUDIO_DIR = Path(__file__).resolve().parent.parent / "downloads"

# Browser detection (reused from playlist.py)
_BROWSERS = [
    "brave",
    "chrome",
    "chromium",
    "edge",
    "firefox",
    "opera",
    "safari",
    "arc",
]


def _find_first_available_browser(log_fn: Callable) -> Optional[str]:
    """Find a browser that has YouTube cookies available."""
    for browser in _BROWSERS:
        try:
            result = subprocess.run(
                ["yt-dlp", "--cookies-from-browser", browser,
                 "--flat-playlist", "--dump-json", "--no-warnings",
                 "https://www.youtube.com/watch?v=dQw4w9WgXcQ"],
                capture_output=True, text=True, timeout=15,
            )
            if result.returncode == 0 and result.stdout.strip():
                log_fn(f"Tarayıcı bulundu: {browser}")
                return browser
        except (subprocess.TimeoutExpired, FileNotFoundError):
            continue
        except Exception:
            continue
    return None


def _run_ytdlp_download(cmd: list, log_fn: Callable) -> Optional[str]:
    """Run yt-dlp with the given command, return mp3 path or None on failure."""
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        stderr = result.stderr.strip()
        # Check if it's a "bot detection" error (retryable)
        if "The page needs to be reloaded" in stderr or "HTTP Error 403" in stderr:
            log_fn(f"  Bot koruması algılandı: {stderr.split('ERROR')[1][:80] if 'ERROR' in stderr else stderr[:80]}")
            return None
        raise RuntimeError(f"Audio download failed: {stderr}")

    # Find the downloaded file
    files = list(AUDIO_DIR.glob("*.mp3"))
    if not files:
        raise FileNotFoundError("No mp3 file found after download.")
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return str(files[0])


def download_audio(video_url: str, output_template: str = None,
                   log_fn: Optional[Callable[[str], None]] = None,
                   cookies_file: Optional[str] = None) -> str:
    """Download audio from a YouTube video as mp3 using yt-dlp.

    Uses a multi-strategy approach:
    1. cookies.txt (provided or project-root)
    2. Browser cookies (Brave, Chrome, Edge, Firefox, etc.)
    3. No cookies (last resort)

    Args:
        video_url: The YouTube video URL.
        output_template: Template for output file path.
        log_fn: Optional callback for log messages.
        cookies_file: Optional path to a cookies.txt file.

    Returns:
        Path to the downloaded mp3 file.
    """
    if log_fn is None:
        log_fn = lambda msg: None

    os.makedirs(AUDIO_DIR, exist_ok=True)

    if output_template is None:
        output_template = str(AUDIO_DIR / "%(id)s.%(ext)s")

    log_fn(f"yt-dlp ile ses indiriliyor: {video_url}")

    # Auto-detect project-root cookies.txt as fallback
    cookies_path = cookies_file
    if not cookies_path:
        project_cookies = Path(__file__).resolve().parent.parent / "cookies.txt"
        if project_cookies.exists():
            cookies_path = str(project_cookies)

    # Base command
    def _build_cmd(extra_auth: list = None) -> list:
        cmd = [
            "yt-dlp",
            "-x",
            "--audio-format", "mp3",
            "--audio-quality", "0",
            "-o", output_template,
            "--no-warnings",
            "--no-playlist",        # ensure we only get one video
        ]
        if extra_auth:
            cmd.extend(extra_auth)
        cmd.append(video_url)
        return cmd

    # ── Strategy 1: cookies.txt ──────────────────────────────────
    if cookies_path:
        log_fn(f"Strateji 1: cookies.txt deneniyor: {cookies_path}")
        path = _run_ytdlp_download(_build_cmd(["--cookies", cookies_path]), log_fn)
        if path:
            size_mb = os.path.getsize(path) / (1024 * 1024)
            log_fn(f"Ses indirildi (çerez dosyası): {path} ({size_mb:.1f} MB)")
            return path
        log_fn("Strateji 1 başarısız (bot koruması), sonraki stratejiye geçiliyor")

    # ── Strategy 2: browser cookies ──────────────────────────────
    log_fn("Strateji 2: tarayıcı çerezleri aranıyor...")
    browser = _find_first_available_browser(log_fn)
    if browser:
        log_fn(f"Strateji 2: {browser} çerezleri ile deneniyor")
        path = _run_ytdlp_download(_build_cmd(["--cookies-from-browser", browser]), log_fn)
        if path:
            size_mb = os.path.getsize(path) / (1024 * 1024)
            log_fn(f"Ses indirildi ({browser} çerezleri): {path} ({size_mb:.1f} MB)")
            return path
        log_fn(f"Strateji 2 başarısız ({browser} çerezleri de bot korumasına takıldı)")

    # ── Strategy 3: no cookies (last resort) ─────────────────────
    log_fn("Strateji 3: çerez olmadan deneniyor...")
    path = _run_ytdlp_download(_build_cmd(), log_fn)
    if path:
        size_mb = os.path.getsize(path) / (1024 * 1024)
        log_fn(f"Ses indirildi (çerez yok): {path} ({size_mb:.1f} MB)")
        return path

    # All strategies failed
    raise RuntimeError(
        "Ses indirilemedi. YouTube bot koruması tüm yöntemleri engelledi.\n\n"
        "Çözüm: Tarayıcınızda (Brave/Chrome/Edge/Firefox) YouTube'a giriş yapın,\n"
        "playlist sayfasını açın ve uygulamayı yeniden başlatın.\n"
        "Alternatif: 'cookies.txt' eklentisi ile güncel çerezlerinizi dışa aktarın."
    )


def transcribe_audio(audio_path: str, language: str = "tr",
                     log_fn: Optional[Callable[[str], None]] = None) -> str:
    """Transcribe an audio file using faster-whisper.

    Args:
        audio_path: Path to the audio file.
        language: Language code (default 'tr' for Turkish).
        log_fn: Optional callback for log messages.

    Returns:
        Full transcript text.
    """
    if log_fn is None:
        log_fn = lambda msg: None

    device = "cuda" if torch.cuda.is_available() else "cpu"
    compute_type = "float16" if device == "cuda" else "int8"
    log_fn(f"Whisper modeli yükleniyor (large-v3, device={device}, compute_type={compute_type})...")

    model = WhisperModel("large-v3", device=device, compute_type=compute_type)

    log_fn(f"Transkripsiyon başladı: {audio_path}")
    segments, info = model.transcribe(audio_path, language=language, beam_size=5)

    log_fn(f"Tahmini dil: {info.language}, olasılık: {info.language_probability:.2f}")

    transcript_parts = []
    segment_count = 0
    for segment in segments:
        transcript_parts.append(segment.text)
        segment_count += 1

    transcript = " ".join(transcript_parts)
    log_fn(f"Transkripsiyon tamam: {segment_count} segment, {len(transcript)} karakter")
    return transcript