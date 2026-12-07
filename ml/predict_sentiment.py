"""Essai interactif du pipeline de sentiment Allociné déjà entraîné."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path
import sys

import joblib

from ml.allocine import ROOT

DEFAULT_RUN = ROOT / "artifacts" / "sentiment" / "baseline-42"
LABELS = {0: "négatif", 1: "positif"}


def load_pipeline(directory: Path):
    manifest = json.loads((directory / "validation.json").read_text(encoding="utf-8"))
    with (directory / "pipeline.joblib").open("rb") as file:
        if file_digest(file, "sha256").hexdigest() != manifest["artifact_sha256"]:
            raise ValueError("l’empreinte du pipeline ne correspond pas au manifeste")
        file.seek(0)
        pipeline = joblib.load(file)

    if set(pipeline.classes_) != set(LABELS) or not callable(getattr(pipeline, "predict_proba", None)):
        raise ValueError("le pipeline doit fournir les probabilités des classes négative et positive")
    return pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=DEFAULT_RUN, help="Dossier d’un artefact local de confiance.")
    args = parser.parse_args()
    try:
        pipeline = load_pipeline(args.run)
    except Exception as error:
        print(f"Impossible de charger le modèle depuis {args.run} : {error}", file=sys.stderr)
        return 1

    print("Saisissez un avis en français ou tapez exit pour quitter.")
    while True:
        try:
            text = input("Avis > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if text.casefold() == "exit":
            return 0
        if not text:
            print("Saisissez un avis non vide.")
            continue

        scores = dict(zip(pipeline.classes_, pipeline.predict_proba([text])[0], strict=True))
        selected = max(scores, key=scores.__getitem__)
        print(f"Sentiment : {LABELS[selected]} | Négatif : {scores[0]:.2%} | Positif : {scores[1]:.2%}")


if __name__ == "__main__":
    raise SystemExit(main())
