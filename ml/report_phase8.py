"""Summarize the trusted frozen baseline and any available commercial results."""

import argparse
from dataclasses import asdict
from datetime import UTC, datetime
import json
from pathlib import Path
import platform

from ml.adapt_sentiment import DEFAULT_OUTPUT as ADAPTATION
from ml.allocine import ROOT, write_json
from ml.inference import Inference
from ml.predict_sentiment import DEFAULT_RUN
from ml.train_themes import DEFAULT_OUTPUT as THEMES


def optional_report(directory):
    path = directory / "test.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def build_report(output):
    engine = Inference()
    validation = json.loads((DEFAULT_RUN / "validation.json").read_text(encoding="utf-8"))
    test = json.loads((DEFAULT_RUN / "test.json").read_text(encoding="utf-8"))
    if validation["artifact_sha256"] != test["artifact_sha256"]:
        raise ValueError("Le rapport de test ne correspond pas au modèle vérifié.")
    artifact = DEFAULT_RUN / "pipeline.joblib"
    report = {
        "reference": {
            "version": f"allocine-{DEFAULT_RUN.name}",
            "trained_at_utc": validation.get("trained_at_utc"),
            "artifact_written_at_utc": datetime.fromtimestamp(artifact.stat().st_mtime, UTC).isoformat(),
            "artifact_sha256": validation["artifact_sha256"],
            "provenance": {"dataset": validation["dataset"], "revision": validation["revision"],
                           "split_sizes": validation["split_sizes"]},
            "classes": {"0": "negative", "1": "positive"},
            "themes": [],
            "hyperparameters": {
                "family": validation["winner"]["family"], "features": validation["winner"]["features"],
                "parameter": validation["winner"]["parameter"], "seed": validation["seed"],
            },
            "libraries": validation["versions"], "verified_python": platform.python_version(),
            "validation": validation["winner"]["validation"], "test": test,
        },
        "commercial_adaptation": optional_report(ADAPTATION),
        "commercial_themes": optional_report(THEMES),
        "offline_smoke_prediction": asdict(engine.predict("Je ne regrette pas cet achat.")),
    }
    write_json(output, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts" / "phase8" / "summary.json")
    args = parser.parse_args()
    build_report(args.output)
    print(args.output)


if __name__ == "__main__":
    main()
