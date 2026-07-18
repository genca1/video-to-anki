"""Fetch video metadata from a YouTube playlist using yt-dlp.

YouTube now requires login for playlist access. This module uses a
multi-strategy approach to authenticate:

1. cookies.txt file in the project root (most reliable)
2. yt-dlp --cookies-from-browser (auto-detects Brave/Chrome/Edge/Firefox/Safari)
3. yt-dlp without cookies (may work for some public playlists)
"""

import json
import subprocess
import logging
import os
from pathlib import Path
from typing import Dict, List, Optional, Callable

logger = logging.getLogger(__name__)

# Browser order: Brave first since user has it, then others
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

PROJECT_ROOT = Path(__file__).resolve().parent.parent
COOKIES_FILE = PROJECT_ROOT / "cookies.txt"


def fetch_playlist_videos(playlist_url: str, max_videos: int = 50,
                          cookies_file: Optional[str] = None,
                          log_fn: Optional[Callable[[str], None]] = None) -> List[Dict[str, str]]:
    """Extract video IDs and titles from a YouTube playlist.

    Tries multiple strategies in order of reliability:
    1. Explicit cookies.txt file (if provided or exists in project root)
    2. Browser cookies (Brave, Chrome, Edge, Firefox, Safari, Opera)
    3. No cookies (may fail for private/unavailable videos)

    Args:
        playlist_url: The full YouTube playlist URL.
        max_videos: Maximum number of videos to process (default 50).
        cookies_file: Optional path to a cookies.txt file.
        log_fn: Optional callback for log messages.

    Returns:
        A list of dicts with 'id', 'title', and 'url' keys.

    Raises:
        RuntimeError: If all methods fail with detailed guidance.
    """
    if log_fn is None:
        log_fn = lambda msg: None

    # Strategy 1: explicit cookies.txt
    if cookies_file:
        log_fn(f"Strateji 1: cookies.txt dosyası kullanılıyor: {cookies_file}")
        videos = _fetch_with_cookies(playlist_url, max_videos=max_videos,
                                     cookies_file=cookies_file)
        if videos:
            log_fn(f"Strateji 1 başarılı: {len(videos)} video bulundu")
            return videos
        log_fn("Strateji 1 başarısız, sonraki stratejiye geçiliyor")

    # Strategy 2: cookies.txt in project root
    if COOKIES_FILE.exists():
        log_fn(f"Strateji 2: proje kökündeki cookies.txt kullanılıyor: {COOKIES_FILE}")
        videos = _fetch_with_cookies(playlist_url, max_videos=max_videos,
                                     cookies_file=str(COOKIES_FILE))
        if videos:
            log_fn(f"Strateji 2 başarılı: {len(videos)} video bulundu")
            return videos
        log_fn("Strateji 2 başarısız, sonraki stratejiye geçiliyor")

    # Strategy 3: try without flat-playlist (web scrape hybrid mode)
    log_fn("Strateji 3: çerez olmadan web scrape modu deneniyor")
    videos = _fetch_with_cookies(playlist_url, max_videos=max_videos,
                                 flat_playlist=False)
    if videos:
        log_fn(f"Strateji 3 başarılı: {len(videos)} video bulundu")
        return videos
    log_fn("Strateji 3 başarısız, sonraki stratejiye geçiliyor")

    # Strategy 4: try browser cookies (flat mode)
    log_fn("Strateji 4: tarayıcı çerezleri aranıyor (flat mode)")
    browser = _find_browser_with_cookies()
    if browser:
        log_fn(f"Tarayıcı bulundu: {browser}")
        videos = _fetch_with_cookies(playlist_url, max_videos=max_videos,
                                     browser=browser)
        if videos:
            log_fn(f"Strateji 4 başarılı ({browser}): {len(videos)} video bulundu")
            return videos
        log_fn("Strateji 4 başarısız, sonraki stratejiye geçiliyor")
    else:
        log_fn("Hiçbir tarayıcıda çerez bulunamadı")

    # Strategy 5: try browser cookies (web scrape mode)
    if browser:
        log_fn(f"Strateji 5: {browser} çerezleri ile web scrape modu deneniyor")
        videos = _fetch_with_cookies(playlist_url, max_videos=max_videos,
                                     browser=browser, flat_playlist=False)
        if videos:
            log_fn(f"Strateji 5 başarılı: {len(videos)} video bulundu")
            return videos
        log_fn("Strateji 5 başarısız, sonraki stratejiye geçiliyor")

    # Strategy 6: try ALL other browsers as a last resort
    log_fn("Strateji 6: diğer tüm tarayıcılar deneniyor")
    for b in _BROWSERS:
        if b == browser:
            continue  # already tried
        log_fn(f"Tarayıcı deneniyor: {b}")
        try:
            videos = _fetch_with_cookies(playlist_url, max_videos=max_videos,
                                         browser=b)
            if videos:
                log_fn(f"Strateji 6 başarılı ({b}): {len(videos)} video bulundu")
                return videos
        except Exception as e:
            log_fn(f"  {b} hatası: {e}")
            continue

    # All strategies failed
    raise RuntimeError(
        "Playlist bulundu ancak video listesi alınamadı.\n\n"
        "Çözüm 1: Tarayıcınızda (Brave/Chrome/Edge/Firefox) YouTube'a giriş yapın "
        "ve playlist sayfasını açın, ardından tekrar deneyin.\n\n"
        "Çözüm 2: cookies.txt dosyası kullanın:\n"
        "  1. Tarayıcınıza 'cookies.txt' eklentisi ekleyin\n"
        "  2. YouTube'da oturum açın\n"
        "  3. Eklenti ile cookies.txt dışa aktarın\n"
        "  4. Dosyayı proje klasörüne koyun veya web arayüzünde yükleyin"
    )


def _find_browser_with_cookies() -> Optional[str]:
    """Find a browser that has YouTube cookies available."""
    for browser in _BROWSERS:
        try:
            result = subprocess.run(
                ["yt-dlp", "--cookies-from-browser", browser,
                 "--flat-playlist", "--dump-json", "--no-warnings",
                 "https://www.youtube.com/watch?v=dQw4w9WgXcQ"],
                capture_output=True, text=True, timeout=15,
            )
            # Check if we got any useful output at all
            if result.returncode == 0 and result.stdout.strip():
                return browser
            # Also check if at least we got a webpage (cookies worked)
            if "YouTube" in result.stderr and "ERROR" not in result.stderr:
                return browser
        except (subprocess.TimeoutExpired, FileNotFoundError):
            continue
        except Exception:
            continue
    return None


def _fetch_with_cookies(
    playlist_url: str,
    max_videos: int = 50,
    browser: Optional[str] = None,
    cookies_file: Optional[str] = None,
    flat_playlist: bool = True,
) -> List[Dict[str, str]]:
    """Run yt-dlp and parse playlist JSON output.

    Args:
        playlist_url: YouTube playlist URL.
        max_videos: Max videos to return.
        browser: Browser name to extract cookies from.
        cookies_file: Path to a cookies.txt file.
        flat_playlist: If True, use --flat-playlist (faster, metadata only).

    Returns:
        List of video dicts, or empty list on failure.
    """
    cmd = [
        "yt-dlp",
        "--dump-json",
        "--no-warnings",
        "--ignore-errors",
        "--extractor-args", "youtubetab:approximate_date",
    ]

    if flat_playlist:
        cmd.append("--flat-playlist")

    if browser:
        cmd.extend(["--cookies-from-browser", browser])
    elif cookies_file:
        cmd.extend(["--cookies", cookies_file])

    cmd.append(playlist_url)

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired:
        logger.warning(f"yt-dlp timed out for {playlist_url}")
        return []
    except FileNotFoundError:
        logger.error("yt-dlp not found. Install it with: pip install yt-dlp")
        return []

    if result.returncode != 0 and not result.stdout.strip():
        logger.warning(f"yt-dlp stderr: {result.stderr[:500]}")
        return []

    videos = []
    seen_ids = set()
    for idx, line in enumerate(result.stdout.strip().split("\n")):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue

        video_id = data.get("id")
        title = data.get("title", "Untitled")

        # Skip non-video entries
        if not video_id or video_id in seen_ids:
            continue
        if video_id == "playlist" or video_id.startswith("PL"):
            continue

        seen_ids.add(video_id)
        url = f"https://www.youtube.com/watch?v={video_id}"
        videos.append({"id": video_id, "title": title, "url": url})
        if len(videos) >= max_videos:
            break

    return videos