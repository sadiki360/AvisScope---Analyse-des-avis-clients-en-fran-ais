"""Adaptateur local des artefacts de confiance au contrat du worker."""

from functools import lru_cache
from dataclasses import replace
from importlib.metadata import version
from os import environ
from pathlib import Path
import sys

from worker.analysis import AnalysisResult

ARTIFACTS = Path(__file__).resolve().parents[1] / "ml" / "artifacts"
DEFAULT_SENTIMENT = ARTIFACTS / "adaptation" / "pseudo-v1" / "combined"
DEFAULT_THEMES = ARTIFACTS / "themes" / "pseudo-v1"
# The training corpus encodes this label without its accent.
THEME_NAMES = {"qualite": "qualité"}


@lru_cache(maxsize=2)
def model(path: Path, kind: str):
    from ml.artifact_io import read_manifest
    from ml.inference import Inference

    directory = path.parent if path.suffix == ".joblib" else path
    if path.suffix == ".joblib" and path.name != "pipeline.joblib":
        raise ValueError("Le fichier d’artefact doit être nommé pipeline.joblib.")
    manifest = read_manifest(directory)
    runtime = manifest["runtime"]
    if runtime["python"].split(".")[:2] != list(map(str, sys.version_info[:2])):
        raise ValueError("Version Python incompatible avec l’artefact.")
    for name in ("numpy", "scipy", "joblib", "scikit-learn"):
        if version(name) != runtime[name]:
            raise ValueError(f"Version incompatible pour {name}.")
    return Inference(**{kind: directory}, load_sentiment=kind == "sentiment"), manifest["artifact_sha256"][:12]


def configured_model(kind: str):
    default = DEFAULT_SENTIMENT if kind == "sentiment" else DEFAULT_THEMES
    path = Path(environ.get(f"REVIEW_{kind.upper()}_MODEL") or default).resolve()
    return model(path, kind)


def preload(*, themes: bool = True):
    configured_model("sentiment")
    if themes:
        configured_model("themes")


def analyze(text: str, *, themes: bool = False) -> AnalysisResult:
    sentiment_model, sentiment_hash = configured_model("sentiment")
    prediction = sentiment_model.predict(text)
    result = AnalysisResult(
        prediction.sentiment, prediction.probabilities[prediction.sentiment],
        sentiment_version=f"{prediction.model_version['sentiment']}@{sentiment_hash}",
    )
    if not themes:
        return result
    theme_model, theme_hash = configured_model("themes")
    theme_prediction = theme_model.predict(text)
    return replace(
        result, themes=tuple(THEME_NAMES.get(label, label) for label in theme_prediction.themes),
        themes_version=f"{theme_prediction.model_version['themes']}@{theme_hash}",
    )
