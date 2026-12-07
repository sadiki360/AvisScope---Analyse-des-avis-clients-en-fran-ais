"""Audit semantic pseudo-labels and prepare a blinded test review sample."""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
from random import Random

from ml.allocine import write_json
from ml.annotation_agreement import ALLOWED, read_annotations
from ml.artifact_io import checksum
from ml.commercial_annotations import corpus, read_rows, THEMES
from ml.prepare_commercial import OUTPUT, write_csv

ORIGIN = "codex_semantic_pseudo_v1"
SEED = 42
SAMPLE_SIZE = 40


def stratified_sample(strata, size, seed=SEED):
    pool = {key: sorted(values) for key, values in sorted(strata.items()) if values}
    total = sum(map(len, pool.values()))
    if not len(pool) <= size <= total or not total:
        raise ValueError("Taille incompatible avec la couverture de toutes les strates.")
    rng = Random(seed)
    for values in pool.values():
        rng.shuffle(values)
    targets = {key: size * len(values) / total for key, values in pool.items()}
    taken = Counter({key: 1 for key in pool})
    while sum(taken.values()) < size:
        eligible = (key for key, values in pool.items() if taken[key] < len(values))
        key = max(eligible, key=lambda item: (targets[item] - taken[item], item))
        taken[key] += 1
    selected = [key for stratum, rows in pool.items() for key in rows[:taken[stratum]]]
    rng.shuffle(selected)
    return selected


def prepare(directory, annotations, output):
    index, partitions = corpus(directory)
    labels = read_annotations(annotations, set(index))
    metadata = {row["review_id"]: row for row in read_rows(annotations)}
    if labels.keys() != index.keys() or any(
        raw.get("origin") != ORIGIN or raw.get("needs_review") not in {"0", "1"}
        or not all(labels[key].get(field) for field in ALLOWED)
        or labels[key]["sentiment"] == "uncertain"
        for key, raw in metadata.items()
    ):
        raise ValueError("Pseudo-labels incomplets ou provenance incohérente.")

    strata = defaultdict(list)
    for key, row in index.items():
        if partitions[key] == "test":
            strata[(row["source"], labels[key]["sentiment"])].append(key)
    selected = stratified_sample(strata, SAMPLE_SIZE)
    ambiguous = [key for key, row in metadata.items() if row["needs_review"] == "1"]

    def distribution(keys):
        return {
            "rows": len(keys), "sources": dict(Counter(index[key]["source"] for key in keys)),
            "sentiments": dict(Counter(labels[key]["sentiment"] for key in keys)),
            "themes": {theme: sum(labels[key][theme] == "1" for key in keys) for theme in THEMES},
            "no_themes": sum(all(labels[key][theme] == "0" for theme in THEMES) for key in keys),
            "flagged": sum(metadata[key]["needs_review"] == "1" for key in keys),
        }

    output.mkdir(parents=True, exist_ok=True)
    sheet = output / "human_review_test.csv"
    fields = ("review_id", "source", "text", "sentiment", *THEMES, "notes")
    if not sheet.exists():
        # UTF-8 with BOM helps desktop spreadsheet programs render French.
        with sheet.open("x", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(index[key] for key in selected)
    else:
        existing = read_rows(sheet)
        if [row["review_id"] for row in existing] != selected or any(
            row.get(field) != index[row["review_id"]][field]
            for row in existing for field in ("source", "text")
        ):
            raise ValueError("La feuille existante ne correspond plus à cet échantillon. Préservez-la séparément.")

    report = {
        "origin": ORIGIN,
        "annotation_sha256": checksum(annotations),
        "partitions_sha256": checksum(directory / "partitions.csv"),
        "corpus_sha256": checksum(directory / "corpus.csv"),
        "total": distribution(list(index)),
        "partitions": {
            name: distribution([key for key, split in partitions.items() if split == name])
            for name in ("train", "validation", "test")
        },
        "ambiguities": [{"review_id": key, "partition": partitions[key]} for key in ambiguous],
        "sample": {
            **distribution(selected), "seed": SEED, "partition": "test",
            "stratified_by": ["source", "pseudo_sentiment"], "review_ids": selected,
        },
    }
    write_json(output / "pseudo_audit.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=OUTPUT)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = prepare(args.directory, args.annotations or args.directory / "annotations_pseudo_v1.csv",
                   args.output or args.directory / "audit_pseudo_v1")
    print(f"{data['total']['rows']} pseudo-labels, {data['total']['flagged']} ambigus, "
          f"{data['sample']['rows']} avis test pour relecture.")


if __name__ == "__main__":
    main()
