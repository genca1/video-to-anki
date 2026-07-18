"""Extract flashcards from a transcript using Ollama (Mistral).

Handles long transcripts by:
1. Chunking into segments that fit within context limits
2. Extracting key points from each chunk (synthesis phase)
3. Generating final flashcards from the combined key points
"""

import json
import requests
from typing import List, Dict, Callable, Optional

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "mistral"

# Conservative limit to stay well within 64K context (~3000 chars ≈ 750 tokens)
CHUNK_SIZE = 3000
OVERLAP = 200


def _ollama_generate(prompt: str, timeout: int = 120, log_fn: Optional[Callable[[str], None]] = None) -> str:
    """Send a prompt to Ollama and return the raw response text."""
    if log_fn is None:
        log_fn = lambda msg: None

    log_fn(f"Ollama ({MODEL}) isteği gönderiliyor, prompt uzunluğu: {len(prompt)} karakter")
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.3,
        }
    }
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
        response.raise_for_status()
        data = response.json()
        response_text = data.get("response", "").strip()
        log_fn(f"Ollama yanıtı: {len(response_text)} karakter")
        return response_text
    except requests.exceptions.RequestException as e:
        log_fn(f"Ollama hatası: {e}")
        if hasattr(e, 'response') and e.response is not None:
            log_fn(f"  Status: {e.response.status_code}, Body: {e.response.text[:500]}")
        raise RuntimeError(f"Ollama request failed: {e}")


def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = OVERLAP,
                log_fn: Optional[Callable[[str], None]] = None) -> List[str]:
    """Split text into overlapping chunks at sentence boundaries."""
    if len(text) <= chunk_size:
        return [text]

    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        if end >= len(text):
            chunks.append(text[start:])
            break

        # Try to break at a sentence end
        search_end = min(end + overlap, len(text))
        sentence_end = max(
            text.rfind(". ", start + chunk_size // 2, search_end),
            text.rfind("? ", start + chunk_size // 2, search_end),
            text.rfind("!\n", start + chunk_size // 2, search_end),
            text.rfind(".\n", start + chunk_size // 2, search_end),
        )
        if sentence_end > start:
            end = sentence_end + 1
        else:
            # Fallback: break at space
            space_end = text.rfind(" ", start + chunk_size // 2, search_end)
            if space_end > start:
                end = space_end

        chunks.append(text[start:end].strip())
        start = end - overlap  # overlap with next chunk

    return [c for c in chunks if c]


def _synthesize_chunk(chunk: str, video_title: str,
                      log_fn: Optional[Callable[[str], None]] = None) -> str:
    """Extract key bullet points from a transcript chunk.

    Returns a synthesis string (Turkish).
    """
    prompt = f"""
Aşağıda "{video_title}" videosundan bir transkript parçası var.
Bu parçadaki EN ÖNEMLİ bilgileri/kavramları 3-5 madde halinde özetle.

Transkript parçası:
{chunk}

Önemli bilgileri kısa ve öz maddeler halinde yaz:
"""
    return _ollama_generate(prompt, timeout=60, log_fn=log_fn)


def _generate_flashcards_from_summaries(all_summaries: str, video_title: str,
                                         log_fn: Optional[Callable[[str], None]] = None) -> List[Dict[str, str]]:
    """Generate Q&A flashcards from the combined summaries of all chunks."""
    prompt = f"""
Aşağıdaki metin, "{video_title}" videosunun tüm transkriptinden çıkarılan önemli noktaların özetidir.
Bu özeti kullanarak videodaki EN ÖNEMLİ 5-10 kavram/bilgi için Anki flashcard'ları oluştur.

Her kart: Soru (front) ve Cevap (back) formatında.

Özet:
{all_summaries}

Yanıtını SADECE aşağıdaki JSON formatında ver, başka hiçbir şey yazma:
[
  {{"question": "Soru 1", "answer": "Cevap 1"}},
  {{"question": "Soru 2", "answer": "Cevap 2"}}
]
"""
    raw = _ollama_generate(prompt, timeout=120, log_fn=log_fn)
    cards = _parse_json_from_response(raw)
    log_fn(f"Flashcard ayrıştırma: {len(cards)} kart bulundu")
    if not cards:
        log_fn(f"Ham yanıt (JSON ayrıştırılamadı): {raw[:300]}...")
    return cards


def extract_flashcards(transcript: str, video_title: str = "",
                       log_fn: Optional[Callable[[str], None]] = None) -> List[Dict[str, str]]:
    """Extract flashcards from a transcript using a synthesis pipeline.

    For long transcripts, the text is chunked, each chunk is synthesized
    into key points, and then flashcards are generated from the combined
    synthesis. This avoids context window issues.

    Args:
        transcript: Full transcript text (any length).
        video_title: Title of the video (for context).
        log_fn: Optional callback for log messages.

    Returns:
        A list of dicts with 'question' and 'answer' keys.
    """
    if log_fn is None:
        log_fn = lambda msg: None

    # Chunk the transcript
    chunks = _chunk_text(transcript, log_fn=log_fn)
    log_fn(f"Transkript {len(chunks)} parçaya bölündü")

    if len(chunks) == 1:
        # Short transcript – generate flashcards directly
        log_fn("Kısa transkript, doğrudan flashcard oluşturuluyor")
        return _generate_flashcards_from_summaries(transcript, video_title, log_fn=log_fn)

    # Phase 1: Synthesize each chunk
    summaries = []
    for i, chunk in enumerate(chunks):
        log_fn(f"Bölüm {i+1}/{len(chunks)} sentezleniyor...")
        summary = _synthesize_chunk(chunk, video_title, log_fn=log_fn)
        summaries.append(f"[Bölüm {i+1}/{len(chunks)} özeti]\n{summary}")

    # Phase 2: Combine summaries and generate flashcards
    combined_summary = "\n\n".join(summaries)
    log_fn(f"Tüm bölüm özetleri birleştirildi: {len(combined_summary)} karakter")
    return _generate_flashcards_from_summaries(combined_summary, video_title, log_fn=log_fn)


# ── JSON parsing helpers ─────────────────────────────────────────────────

def _parse_json_from_response(raw: str) -> List[Dict[str, str]]:
    """Extract a JSON list from the model response, handling markdown fences."""
    # Remove markdown code fences if present
    if "```json" in raw:
        raw = raw.split("```json")[1].split("```")[0].strip()
    elif "```" in raw:
        raw = raw.split("```")[1].split("```")[0].strip()

    try:
        cards = json.loads(raw)
        if isinstance(cards, list):
            # Validate structure
            validated = []
            for c in cards:
                if isinstance(c, dict) and "question" in c and "answer" in c:
                    validated.append({"question": c["question"].strip(),
                                      "answer": c["answer"].strip()})
            return validated
    except json.JSONDecodeError:
        pass

    # Fallback: try line-by-line parsing
    return _fallback_parse(raw)


def _fallback_parse(raw: str) -> List[Dict[str, str]]:
    """Fallback parsing if JSON extraction fails."""
    cards = []
    lines = raw.strip().split("\n")
    current_q = None
    for line in lines:
        line = line.strip()
        if line.lower().startswith("soru") or line.lower().startswith("question"):
            # Extract after colon
            parts = line.split(":", 1)
            if len(parts) > 1:
                current_q = parts[1].strip()
        elif line.lower().startswith("cevap") or line.lower().startswith("answer"):
            parts = line.split(":", 1)
            if len(parts) > 1 and current_q:
                cards.append({"question": current_q, "answer": parts[1].strip()})
                current_q = None
    return cards