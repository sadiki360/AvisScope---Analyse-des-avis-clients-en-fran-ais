"""Explore the verified local Allociné snapshot without modifying it."""

import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
from statistics import median

from ml.allocine import DATA_DIR, LABELS, STATS_PATH, config, load_local, write_json


def summarize_split(split, *, include_examples: bool = False) -> tuple[dict, Counter]:
    texts = Counter()
    labeled_texts = set()
    counts = dict.fromkeys(LABELS.values(), 0)
    missing = {"review": 0, "label": 0, "rows": 0}
    lengths = []
    candidates = {label: [] for label in LABELS} if include_examples else None
    empty = invalid_labels = exact_labeled_duplicates = 0

    row = 0
    for batch in split.iter(batch_size=2_048):
        for review, label in zip(batch["review"], batch["label"], strict=True):
            if review is None or label is None:
                missing["rows"] += 1
            if label is None:
                missing["label"] += 1
            elif label in LABELS:
                counts[LABELS[label]] += 1
            else:
                invalid_labels += 1

            if review is None:
                missing["review"] += 1
            else:
                length = len(review)
                lengths.append(length)
                blank = not review.strip()
                empty += int(blank)
                texts[review] += 1
                pair = review, label
                if pair in labeled_texts:
                    exact_labeled_duplicates += 1
                labeled_texts.add(pair)
                if candidates is not None and not blank and label in LABELS:
                    candidates[label].append((length, row))
            row += 1

    summary = {
        "rows": len(split),
        "classes": counts,
        "missing": missing,
        "blank_reviews": empty,
        "invalid_labels": invalid_labels,
        "exact_text_duplicates": sum(texts.values()) - len(texts),
        "exact_row_duplicates": exact_labeled_duplicates,
        "text_length_chars": {
            "min": min(lengths) if lengths else None,
            "max": max(lengths) if lengths else None,
            "mean": sum(lengths) / len(lengths) if lengths else None,
            "median": median(lengths) if lengths else None,
        },
    }
    if candidates is not None:
        examples = {}
        for label, rows in candidates.items():
            if rows:
                middle = median(length for length, _ in rows)
                length, index = min(rows, key=lambda item: (abs(item[0] - middle), item[1]))
                examples[LABELS[label]] = {
                    "row_index": index, "label": label, "length_chars": length,
                    "excerpt": split[index]["review"][:100],
                }
        summary["examples"] = examples
    return summary, texts


def explore(dataset, provenance: dict) -> dict:
    summaries = {}
    counters = {}
    for name in ("train", "validation", "test"):
        summaries[name], counters[name] = summarize_split(
            dataset[name], include_examples=name == "train"
        )
    overlaps = {}
    for left, right in combinations(counters, 2):
        common = counters[left].keys() & counters[right].keys()
        overlaps[f"{left}__{right}"] = {
            "distinct_shared_texts": len(common),
            "rows_left": sum(counters[left][text] for text in common),
            "rows_right": sum(counters[right][text] for text in common),
        }
    shared_three = (
        counters["train"].keys() & counters["validation"].keys() & counters["test"].keys()
    )
    return {
        "format": 1, "provenance": provenance,
        "total_reviews": sum(summary["rows"] for summary in summaries.values()),
        "partitions": summaries, "cross_partition_exact_texts": overlaps,
        "distinct_texts_in_all_partitions": len(shared_three),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DATA_DIR)
    parser.add_argument("--output", type=Path, default=STATS_PATH)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.input.resolve()):
        parser.error("Écrivez le rapport hors du dossier des données brutes.")
    try:
        dataset, manifest = load_local(args.input, config())
        results = explore(dataset, manifest)
        write_json(args.output, results)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{results['total_reviews']} reviews | {args.output}")


if __name__ == "__main__":
    main()
