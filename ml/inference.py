"""Structured offline inference from explicitly trusted local model directories."""

from dataclasses import dataclass

from ml.artifact_io import load_verified, read_manifest
from ml.predict_sentiment import DEFAULT_RUN, load_pipeline
from ml.train_themes import THEMES, probabilities


@dataclass
class Prediction:
    sentiment: str | None
    probabilities: dict[str, float] | None
    themes: list[str] | None
    model_version: dict[str, str | None]


class Inference:
    def __init__(self, *, reference=DEFAULT_RUN, sentiment=None, themes=None, load_sentiment=True):
        self._sentiment = None
        self._themes = None
        self._theme_manifest = None
        self._versions = {"sentiment": None, "themes": None}
        if load_sentiment:
            if sentiment is None:
                self._sentiment = load_pipeline(reference)
                self._versions["sentiment"] = f"allocine-{reference.name}"
            else:
                manifest = read_manifest(sentiment)
                if manifest.get("kind") != "sentiment":
                    raise ValueError("Artefact de sentiment attendu.")
                self._sentiment = load_verified(sentiment / "pipeline.joblib", manifest["artifact_sha256"])
                self._versions["sentiment"] = manifest["version"]
            if set(self._sentiment.classes_) != {0, 1} or not hasattr(self._sentiment, "predict_proba"):
                raise ValueError("Le modèle binaire doit fournir les probabilités des deux classes.")
        if themes is not None:
            manifest = read_manifest(themes)
            labels, thresholds = manifest["themes"], manifest["thresholds"]
            if (
                manifest["kind"] != "themes" or not labels or len(labels) != len(set(labels))
                or not set(labels) <= set(THEMES) or len(thresholds) != len(labels)
                or not all(0 <= threshold <= 1 for threshold in thresholds)
            ):
                raise ValueError("Manifeste des thèmes invalide.")
            self._themes = load_verified(themes / "pipeline.joblib", manifest["artifact_sha256"])
            self._theme_manifest = manifest
            self._versions["themes"] = manifest["version"]

    def predict(self, text: str) -> Prediction:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Saisissez un avis non vide.")
        sentiment, scores, detected = None, None, None
        if self._sentiment is not None:
            raw = self._sentiment.predict_proba([text])[0]
            names = {0: "negative", 1: "positive"}
            scores = {names[label]: float(value) for label, value in zip(self._sentiment.classes_, raw, strict=True)}
            sentiment = max(scores, key=scores.__getitem__)
        if self._themes is not None:
            labels = self._theme_manifest["themes"]
            raw = probabilities(self._themes, [text], labels)[0]
            detected = [label for label, value, cutoff in zip(
                labels, raw, self._theme_manifest["thresholds"], strict=True
            ) if value >= cutoff]
        return Prediction(sentiment, scores, detected, self._versions.copy())
