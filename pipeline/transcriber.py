"""Transcribe Turkish audio using faster-whisper."""

import os
import subprocess
from pathlib import Path
from typing import Callable, Optional
from faster_whisper import WhisperModel

# Determine the best device automatically
import torch

AUDIO_DIR = Path(__file__).resolve().parent.parent / "downloads"


def download_audio(video_url: str, output_template: str = None,
                   log_fn: Optional[Callable[[str], None]] = None,
                   cookies_file: Optional[str] = None) -> str:
    """Download audio from a YouTube video as mp3 using yt-dlp.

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

    # Try project-root cookies.txt as fallback
    cookies_path = cookies_file
    if not cookies_path:
        project_cookies = Path(__file__).resolve().parent.parent / "cookies.txt"
        if project_cookies.exists():
            cookies_path = str(project_cookies)

    cmd = [
        "yt-dlp",
        "-x",                     # extract audio
        "--audio-format", "mp3",
        "--audio-quality", "0",   # best quality
        "-o", output_template,
        "--no-warnings",
    ]

    if cookies_path:
        cmd.extend(["--cookies", cookies_path])
        log_fn(f"Çerez dosyası kullanılıyor: {cookies_path}")

    cmd.append(video_url)

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Audio download failed: {result.stderr.strip()}")

    # Find the downloaded file – yt-dlp uses video id
    files = list(AUDIO_DIR.glob("*.mp3"))
    if not files:
        raise FileNotFoundError("No mp3 file found after download.")
    # Return the most recently modified file
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    downloaded = str(files[0])
    size_mb = os.path.getsize(downloaded) / (1024 * 1024)
    log_fn(f"Ses indirildi: {downloaded} ({size_mb:.1f} MB)")
    return downloaded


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