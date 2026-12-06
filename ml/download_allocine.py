"""Download and verify a pinned Hugging Face dataset, without altering its splits."""

import argparse
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from ml.allocine import (
    CACHE_DIR, DATA_DIR, LABELS, MANIFEST, config, expected_sizes, inventory, load_local,
    validate, write_json,
)


def download(directory: Path) -> tuple[dict, bool]:
    os.environ.setdefault("HF_HOME", str(CACHE_DIR))
    settings = config()
    if directory.exists():
        try:
            _, manifest = load_local(directory, settings)
        except (OSError, ValueError) as error:
            raise ValueError(
                f"Copie locale invalide dans {directory}. Déplacez-la avant de retélécharger. {error}"
            ) from error
        return manifest, False

    from datasets import __version__, load_dataset
    from huggingface_hub import HfApi

    repo = settings["dataset"]
    revision = settings.get("revision") or HfApi().dataset_info(repo, token=False).sha
    if not revision or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("La révision doit être une empreinte de commit Hugging Face.")
    sizes = expected_sizes(settings)
    directory.parent.mkdir(parents=True, exist_ok=True)
    started = perf_counter()
    dataset = load_dataset(repo, revision=revision, cache_dir=str(CACHE_DIR / "datasets"), token=False)
    load_seconds = perf_counter() - started
    validate(dataset, sizes)
    save_started = perf_counter()
    # A normal sibling directory inherits the destination's ACL on Windows.
    snapshot = directory.parent / f".allocine-staging-{uuid4().hex}"
    snapshot.mkdir()
    dataset.save_to_disk(str(snapshot))
    files = inventory(snapshot)
    manifest = {
        "format": 1,
        "dataset": repo,
        "url": f"https://huggingface.co/datasets/{repo}/tree/{revision}",
        "revision": revision,
        "retrieved_at_utc": datetime.now(UTC).isoformat(),
        "datasets_version": __version__,
        "partitions": sizes,
        "columns": {"review": "string", "label": "ClassLabel"},
        "labels": LABELS,
        "load_seconds": round(load_seconds, 3),
        "save_and_hash_seconds": round(perf_counter() - save_started, 3),
        "payload_bytes": sum(file["bytes"] for file in files.values()),
        "files": files,
    }
    write_json(snapshot / MANIFEST, manifest)
    snapshot.rename(directory)
    return manifest, True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DATA_DIR)
    args = parser.parse_args()
    try:
        manifest, downloaded = download(args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print("Downloaded and verified." if downloaded else "Verified local dataset; no download.")
    print(f"Revision: {manifest['revision']}")
    print(f"Payload: {manifest['payload_bytes']} bytes | load: {manifest['load_seconds']} s")


if __name__ == "__main__":
    main()
