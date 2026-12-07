"""Compute agreement from two independently completed annotation files."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from ml.prepare_commercial import OUTPUT

ALLOWED = {
    "sentiment": {"negative", "positive", "neutral", "mixed", "uncertain"},
    **{theme: {"0", "1"} for theme in ("livraison", "prix", "qualite", "service")},
}


def read_annotations(path: Path, expected: set[str]) -> dict:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not {"review_id", *ALLOWED}.issubset(reader.fieldnames or ()):
            raise ValueError(f"Invalid annotation columns: {path}")
        rows = {}
        for row in reader:
            key = row["review_id"]
            if key not in expected or key in rows:
                raise ValueError(f"Invalid or duplicate review identifier: {key}")
            labels = {field: (row[field] or "").strip() for field in ALLOWED}
            for field, label in labels.items():
                if label and label not in ALLOWED[field]:
                    raise ValueError(f"Invalid value in {field} for {key}.")
            rows[key] = labels
    return rows


def paired_agreement(pairs: list[tuple[str, str]]) -> dict:
    n = len(pairs)
    if not n:
        return {"pairs": 0, "agreement": None, "kappa": None}
    a = Counter(left for left, _ in pairs)
    b = Counter(right for _, right in pairs)
    observed = sum(left == right for left, right in pairs) / n
    expected = sum(count * b[label] for label, count in a.items()) / (n * n)
    return {"pairs": n, "agreement": observed,
            "kappa": (observed - expected) / (1 - expected) if expected < 1 else None}


def summarize(directory: Path) -> dict:
    with (directory / "corpus.csv").open(encoding="utf-8-sig", newline="") as file:
        keys = {row["review_id"] for row in csv.DictReader(file)}
    first_path, second_path = (directory / f"annotations_{name}.csv" for name in ("a", "b"))
    if first_path.samefile(second_path):
        raise ValueError("Provide two distinct annotation files.")
    first = read_annotations(first_path, keys)
    second = read_annotations(second_path, keys)
    return {
        field: paired_agreement([
            (first[key][field], second[key][field]) for key in first.keys() & second
            if first[key][field] and second[key][field]
        ])
        for field in ALLOWED
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(json.dumps(summarize(args.directory), indent=2))


if __name__ == "__main__":
    main()
