"""Flask web app: YouTube Playlist → Anki Flashcards."""

import os
import uuid
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_file

from pipeline import (
    fetch_playlist_videos,
    download_audio,
    transcribe_audio,
    extract_flashcards,
    create_anki_deck,
)

app = Flask(__name__)

# Upload folder for cookies.txt
UPLOAD_FOLDER = Path(__file__).resolve().parent / "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# ── In-memory task store ─────────────────────────────────────────────────
# Each task: { id, status, progress, total, error, result_path, logs }
_tasks: dict = {}
_lock = threading.Lock()


def _update_task(task_id: str, **kwargs):
    with _lock:
        if task_id in _tasks:
            _tasks[task_id].update(kwargs)


def _add_log(task_id: str, message: str):
    """Append a timestamped log entry to the task."""
    timestamp = datetime.now().strftime("%H:%M:%S")
    with _lock:
        if task_id in _tasks:
            _tasks[task_id].setdefault("logs", []).append(f"[{timestamp}] {message}")


def _process_playlist(task_id: str, playlist_url: str, cookies_file: str = None):
    """Background worker that runs the full pipeline."""
    # Create a log callback that prefixes messages for this task
    def log(msg: str):
        _add_log(task_id, msg)

    try:
        # 1. Fetch playlist
        _update_task(task_id, status="fetching", progress=0,
                     message="Playlist bilgileri alınıyor...")
        log(f"Playlist alınıyor: {playlist_url}")
        log(f"Cookies dosyası: {cookies_file or 'kullanılmıyor'}")

        try:
            videos = fetch_playlist_videos(playlist_url, max_videos=50,
                                           cookies_file=cookies_file,
                                           log_fn=log)
        except Exception as e:
            log(f"Playlist hatası:\n{traceback.format_exc()}")
            _update_task(task_id, status="error",
                         message=f"Playlist alınamadı: {e}")
            return

        total = len(videos)
        _update_task(task_id, total=total)
        log(f"Playlist bulundu: {total} video")

        if not videos:
            _update_task(task_id, status="error", message="Playlist boş veya bulunamadı.")
            return

        all_cards = []
        source_map = {}

        for idx, video in enumerate(videos):
            title = video["title"]
            video_url = video["url"]
            _update_task(
                task_id,
                status="processing",
                progress=idx,
                current_video=idx + 1,
                message=f"[{idx+1}/{total}] {title} — indiriliyor...",
            )
            log(f"[{idx+1}/{total}] {title} başlatılıyor")

            # 2. Download audio
            _update_task(task_id, message=f"[{idx+1}/{total}] {title} — indiriliyor...")
            try:
                audio_path = download_audio(video_url, log_fn=log, cookies_file=cookies_file)
                size_mb = os.path.getsize(audio_path) / (1024 * 1024)
                log(f"[{idx+1}/{total}] {title} — indirildi ({size_mb:.1f} MB): {audio_path}")
            except Exception as e:
                log(f"[{idx+1}/{total}] {title} — indirme hatası:\n{traceback.format_exc()}")
                _update_task(task_id, message=f"[{idx+1}/{total}] {title} — indirme hatası: {e}")
                continue

            # 3. Transcribe
            _update_task(task_id, message=f"[{idx+1}/{total}] {title} — transkripsiyon yapılıyor...")
            log(f"[{idx+1}/{total}] {title} — transkripsiyon başlatıldı")
            try:
                transcript = transcribe_audio(audio_path, log_fn=log)
                char_count = len(transcript)
                log(f"[{idx+1}/{total}] {title} — transkripsiyon tamam ({char_count} karakter)")
            except Exception as e:
                log(f"[{idx+1}/{total}] {title} — transkripsiyon hatası:\n{traceback.format_exc()}")
                _update_task(task_id, message=f"[{idx+1}/{total}] {title} — transkripsiyon hatası: {e}")
                _cleanup_audio(audio_path)
                continue

            # 4. Extract flashcards
            _update_task(task_id, message=f"[{idx+1}/{total}] {title} — flashcard'lar oluşturuluyor...")
            log(f"[{idx+1}/{total}] {title} — Ollama flashcard oluşturma başladı")
            try:
                cards = extract_flashcards(transcript, video_title=title, log_fn=log)
                log(f"[{idx+1}/{total}] {title} — {len(cards)} flashcard oluşturuldu")
            except Exception as e:
                log(f"[{idx+1}/{total}] {title} — flashcard hatası:\n{traceback.format_exc()}")
                _update_task(task_id, message=f"[{idx+1}/{total}] {title} — flashcard hatası: {e}")
                _cleanup_audio(audio_path)
                continue

            # Store cards with source info
            offset = len(all_cards)
            for ci, card in enumerate(cards):
                all_cards.append(card)
                source_map[offset + ci] = title

            # Cleanup audio
            _cleanup_audio(audio_path)

        _add_log(task_id, f"Toplam flashcard: {len(all_cards)} (kaynak sayısı: {len(source_map)})")

        if not all_cards:
            _add_log(task_id, "❌ Hiç flashcard oluşturulamadı. Tüm videolar başarısız oldu.")
            _update_task(task_id, status="error",
                         message="Hiç flashcard oluşturulamadı. Tüm videolar başarısız oldu.")
            return

        # 5. Export to Anki
        _update_task(task_id, message="Anki destesi oluşturuluyor...")
        _add_log(task_id, "Anki destesi oluşturuluyor...")
        try:
            deck_name = f"YouTube - {playlist_url.split('list=')[-1][:12]}"
            result_path = create_anki_deck(all_cards, deck_name=deck_name, source_map=source_map, log_fn=log)
            _add_log(task_id, f"✅ Anki destesi kaydedildi: {result_path}")
        except Exception as e:
            _add_log(task_id, f"Anki dışa aktarma hatası:\n{traceback.format_exc()}")
            _update_task(task_id, status="error",
                         message=f"Anki dışa aktarma hatası: {e}")
            return

        _update_task(task_id, status="complete", progress=total,
                     message=f"✅ {len(all_cards)} flashcard oluşturuldu!",
                     result_path=result_path)

    except Exception as e:
        _add_log(task_id, f"Beklenmeyen hata:\n{traceback.format_exc()}")
        _update_task(task_id, status="error", message=f"Beklenmeyen hata: {str(e)}")


def _cleanup_audio(audio_path: str):
    """Remove downloaded audio file after processing."""
    try:
        if os.path.exists(audio_path):
            os.remove(audio_path)
    except Exception:
        pass


# ── Routes ───────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/start", methods=["POST"])
def start_processing():
    """Start a new playlist processing task."""
    data = request.get_json()
    playlist_url = data.get("url", "").strip()

    if not playlist_url:
        return jsonify({"error": "Lütfen bir YouTube playlist URL'si girin."}), 400

    task_id = str(uuid.uuid4())
    _tasks[task_id] = {
        "id": task_id,
        "status": "queued",
        "progress": 0,
        "total": 0,
        "current_video": 0,
        "message": "Sıraya alındı...",
        "error": None,
        "result_path": None,
        "logs": [],
    }

    _add_log(task_id, f"Task oluşturuldu: {task_id}")
    _add_log(task_id, f"Playlist: {playlist_url}")

    # Check for cookies file
    cookies_file = data.get("cookies_file")

    # Start background thread
    thread = threading.Thread(
        target=_process_playlist,
        args=(task_id, playlist_url),
        kwargs={"cookies_file": cookies_file},
        daemon=True,
    )
    thread.start()
    _add_log(task_id, "Arkaplan işlemi başlatıldı")

    return jsonify({"task_id": task_id})


@app.route("/upload-cookies", methods=["POST"])
def upload_cookies():
    """Upload a cookies.txt file from the web UI."""
    if "file" not in request.files:
        return jsonify({"error": "Dosya gönderilmedi."}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "Dosya seçilmedi."}), 400

    if not file.filename.endswith(".txt"):
        return jsonify({"error": "Lütfen .txt dosyası yükleyin."}), 400

    # Save with a unique name
    filename = f"cookies_{uuid.uuid4().hex[:8]}.txt"
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    file.save(filepath)

    return jsonify({"filepath": filepath, "message": "✅ Cookies dosyası yüklendi!"})


@app.route("/progress/<task_id>")
def get_progress(task_id: str):
    """Poll endpoint for task progress."""
    with _lock:
        task = _tasks.get(task_id)

    if not task:
        return jsonify({"error": "Task bulunamadı."}), 404

    return jsonify({
        "status": task["status"],
        "progress": task["progress"],
        "total": task["total"],
        "current_video": task.get("current_video", 0),
        "message": task.get("message", ""),
        "error": task.get("error"),
        "logs": task.get("logs", []),
    })


@app.route("/download/<task_id>")
def download_result(task_id: str):
    """Download the generated .apkg file."""
    with _lock:
        task = _tasks.get(task_id)

    if not task or not task.get("result_path"):
        return jsonify({"error": "Dosya bulunamadı."}), 404

    return send_file(
        task["result_path"],
        as_attachment=True,
        download_name=os.path.basename(task["result_path"]),
        mimetype="application/octet-stream",
    )


@app.route("/cleanup/<task_id>", methods=["POST"])
def cleanup_task(task_id: str):
    """Remove completed/errored task from memory."""
    with _lock:
        _tasks.pop(task_id, None)
    return jsonify({"ok": True})


@app.route("/logs/<task_id>")
def get_logs(task_id: str):
    """Get full logs for a task as plain text."""
    with _lock:
        task = _tasks.get(task_id)

    if not task:
        return jsonify({"error": "Task bulunamadı."}), 404

    logs = task.get("logs", [])
    return "\n".join(logs), 200, {"Content-Type": "text/plain; charset=utf-8"}


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5001)