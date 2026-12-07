"""Text normalization shared by future training and inference."""

import re
from html import unescape
from unicodedata import normalize

_TAGS = re.compile(r"</?[A-Za-z][^<>]*>")
_URLS = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>]+")
_APOSTROPHES = str.maketrans({"’": "'", "ʼ": "'", "\u200b": None, "\ufeff": None})


def _replace_url(match: re.Match) -> str:
    url = match.group()
    trailing = url[len(url.rstrip(".,!?;:)]}")):]
    return f" url {trailing}"


def normalize_text(text: str) -> str:
    """Normalize Unicode and whitespace while preserving punctuation and accents."""
    text = normalize("NFC", unescape(text)).translate(_APOSTROPHES).lower()
    text = _URLS.sub(_replace_url, _TAGS.sub(" ", text))
    return " ".join(text.split())
