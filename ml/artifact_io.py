"""Local trusted Joblib artifacts and experiment metadata."""

from datetime import UTC, datetime
from hashlib import file_digest
from importlib.metadata import version
import json
import platform

import joblib

from ml.allocine import write_json


def checksum(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def load_verified(path, expected):
    with path.open("rb") as file:
        if file_digest(file, "sha256").hexdigest() != expected:
            raise ValueError(f"Empreinte SHA-256 invalide : {path.name}")
        file.seek(0)
        return joblib.load(file)


def save_pipeline(directory, model, metadata):
    directory.mkdir(parents=True, exist_ok=False)
    path = directory / "pipeline.joblib"
    joblib.dump(model, path, compress=3)
    write_json(directory / "manifest.json", {
        **metadata,
        "version": directory.name,
        "trained_at_utc": datetime.now(UTC).isoformat(),
        "runtime": {
            "python": platform.python_version(),
            **{name: version(name) for name in ("numpy", "scipy", "joblib", "scikit-learn")},
        },
        "artifact_sha256": checksum(path),
    })


def read_manifest(directory):
    return json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
