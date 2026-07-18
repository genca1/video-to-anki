"""Export flashcards to Anki .apkg format using genanki."""

import genanki
import hashlib
from typing import List, Dict
from pathlib import Path

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "outputs"

# A unique model ID generated from a hash
MODEL_ID = abs(hash("YoutubeFlashcardModel")) % (2**31)
DECK_ID = abs(hash("YoutubeFlashcardDeck")) % (2**31)


def _create_model() -> genanki.Model:
    """Create the Anki note model (Basic type with Question/Answer)."""
    return genanki.Model(
        MODEL_ID,
        "YouTube Flashcard",
        fields=[
            {"name": "Question"},
            {"name": "Answer"},
            {"name": "Source"},  # video title
        ],
        templates=[
            {
                "name": "Card 1",
                "qfmt": "{{Question}}<br><br><small>Kaynak: {{Source}}</small>",
                "afmt": "{{FrontSide}}<hr id='answer'>{{Answer}}",
            },
        ],
        model_type=genanki.Model.FRONT_BACK,
    )


def create_anki_deck(
    cards: List[Dict[str, str]],
    deck_name: str = "YouTube Flashcards",
    source_map: Dict[int, str] = None,
) -> str:
    """Create an .apkg file from a list of flashcards.

    Args:
        cards: List of dicts with 'question' and 'answer'.
        deck_name: Name for the Anki deck.
        source_map: Optional mapping from card index to video title.

    Returns:
        Path to the generated .apkg file.
    """
    import os
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    deck = genanki.Deck(DECK_ID, deck_name)
    model = _create_model()

    for idx, card in enumerate(cards):
        source = (source_map or {}).get(idx, "")
        note = genanki.Note(
            model=model,
            fields=[card["question"], card["answer"], source],
        )
        deck.add_note(note)

    # Generate a unique filename
    safe_name = deck_name.replace(" ", "_").replace("/", "_")
    output_path = str(OUTPUT_DIR / f"{safe_name}_{hash(deck_name) % 10000}.apkg")

    genanki.Package(deck).write_to_file(output_path)
    return output_path