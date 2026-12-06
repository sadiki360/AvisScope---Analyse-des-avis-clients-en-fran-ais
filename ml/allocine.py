"""Shared schema and provenance checks for the official Allociné snapshot."""

import hashlib
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data" / "raw" / "allocine"
CACHE_DIR = ROOT / "data" / "cache" / "huggingface"
STATS_PATH = ROOT / "artifacts" / "allocine" / "statistics.json"
MANIFEST = "avisscope_manifest.json"
LABELS = {0: "negative", 1: "positive"}


def config() -> dict:
    with (ROOT / "config" / "baseline.toml").open("rb") as file:
        return tomllib.load(file)["allocine"]


def expected_sizes(settings: dict) -> dict[str, int]:
    return {name: settings[f"{name}_size"] for name in ("train", "validation", "test")}


def validate(dataset, sizes: dict[str, int]) -> None:
    from datasets import ClassLabel, DatasetDict, Value

    if not isinstance(dataset, DatasetDict) or set(dataset) != set(sizes):
        raise ValueError(f"Partitions attendues : {', '.join(sizes)}.")
    for name, size in sizes.items():
        split = dataset[name]
        if len(split) != size:
            raise ValueError(f"{name} : {len(split)} avis au lieu de {size}.")
        if set(split.column_names) != {"review", "label"}:
            raise ValueError(f"{name} : colonnes attendues review et label.")
        review, label = split.features["review"], split.features["label"]
        if not isinstance(review, Value) or review.dtype != "string":
            raise ValueError(f"{name} : review doit être de type string.")
        if not isinstance(label, ClassLabel) or label.names != ["neg", "pos"]:
            raise ValueError(f"{name} : ClassLabel doit associer 0 à neg et 1 à pos.")


def inventory(directory: Path) -> dict:
    files = {}
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path != directory / MANIFEST:
            with path.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            files[path.relative_to(directory).as_posix()] = {
                "bytes": path.stat().st_size, "sha256": digest,
            }
    return files


def load_local(directory: Path, settings: dict):
    from datasets import load_from_disk

    manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    if (
        manifest.get("format") != 1 or manifest.get("dataset") != settings["dataset"]
        or not re.fullmatch(r"[a-f0-9]{40}", manifest.get("revision", ""))
        or (settings.get("revision") and manifest["revision"] != settings["revision"])
    ):
        raise ValueError("Manifeste incompatible avec la source ou la révision attendue.")
    if manifest.get("files") != inventory(directory):
        raise ValueError("L’inventaire ou les empreintes du dataset local ne correspondent pas.")
    dataset = load_from_disk(str(directory))
    validate(dataset, expected_sizes(settings))
    return dataset, manifest


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
