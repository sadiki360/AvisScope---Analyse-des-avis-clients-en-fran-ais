"""Text normalization shared by future training and inference."""

from unicodedata import normalize


def normalize_text(text: str) -> str:
    """Normalize Unicode and whitespace while preserving punctuation and accents."""
    return " ".join(normalize("NFC", text).split())
