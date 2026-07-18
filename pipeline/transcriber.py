"""Transcribe Turkish audio using faster-whisper."""

import os
import subprocess
from pathlib import Path
from faster_whisper import WhisperModel

# Determine the best device automatically
import torch

AUDIO_DIR = Path(__file__).resolve().parent.parent / "downloads"


def download_audio(video_url: str, output_template: str = None) -> str:
    """Download audio from a YouTube video as mp3 using yt-dlp.

    Args:
        video_url: The YouTube video URL.
        output_template: Template for output file path.

    Returns:
        Path to the downloaded mp3 file.
    """
    os.makedirs(AUDIO_DIR, exist_ok=True)

    if output_template is None:
        output_template = str(AUDIO_DIR / "%(id)s.%(ext)s")

    cmd = [
        "yt-dlp",
        "-x",                     # extract audio
        "--audio-format", "mp3",
        "--audio-quality", "0",   # best quality
        "-o", output_template,
        "--no-warnings",
        video_url,
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Audio download failed: {result.stderr.strip()}")

    # Find the downloaded file – yt-dlp uses video id
    files = list(AUDIO_DIR.glob("*.mp3"))
    if not files:
        raise FileNotFoundError("No mp3 file found after download.")
    # Return the most recently modified file
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return str(files[0])


def transcribe_audio(audio_path: str, language: str = "tr") -> str:
    """Transcribe an audio file using faster-whisper.

    Args:
        audio_path: Path to the audio file.
        language: Language code (default 'tr' for Turkish).

    Returns:
        Full transcript text.
    """
    device = "cuda" if torch.cuda.is_available() else "cpu"
    compute_type = "float16" if device == "cuda" else "int8"

    model = WhisperModel("large-v3", device=device, compute_type=compute_type)

    segments, _ = model.transcribe(audio_path, language=language, beam_size=5)

    transcript_parts = []
    for segment in segments:
        transcript_parts.append(segment.text)

    return " ".join(transcript_parts)