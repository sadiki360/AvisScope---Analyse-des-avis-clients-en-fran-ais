"""Optional independent check of frozen models after human review is complete."""

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from ml.adapt_sentiment import LABELS, scores
from ml.allocine import write_json
from ml.annotation_agreement import ALLOWED, read_annotations
from ml.artifact_io import checksum, load_verified, read_manifest
from ml.commercial_annotations import corpus, read_rows
from ml.predict_sentiment import DEFAULT_RUN, load_pipeline
from ml.prepare_commercial import OUTPUT
from ml.report_pseudo_experiments import BUILD_ADAPTATION, BUILD_THEMES
from ml.train_themes import compare


def verified_rows(directory, audit, sheet):
    index, partitions = corpus(directory)
    expected = audit["sample"]["review_ids"]
    if (
        checksum(directory / "corpus.csv") != audit["corpus_sha256"]
        or checksum(directory / "partitions.csv") != audit["partitions_sha256"]
    ):
        raise ValueError("Le corpus ou les partitions ne correspondent plus à l’audit.")
    raw = read_rows(sheet)
    if [row["review_id"] for row in raw] != expected or any(
        partitions.get(key) != "test" for key in expected
    ):
        raise ValueError("La feuille doit conserver exactement les identifiants du test sélectionné.")
    if any(
        row.get(field) != index[row["review_id"]][field] for row in raw for field in ("text", "source")
    ):
        raise ValueError("Le texte ou la source d’un avis a été modifié.")
    labels = read_annotations(sheet, set(expected))
    complete = [
        (index[key], labels[key]) for key in expected
        if all(labels[key].get(field) for field in ALLOWED) and labels[key]["sentiment"] != "uncertain"
    ]
    if len(complete) != len(expected):
        raise ValueError(f"{len(complete)}/{len(expected)} fiches humaines complètes. Terminez la relecture.")
    return complete


def evaluate(directory, sheet, output):
    audit = json.loads((directory / "audit_pseudo_v1" / "pseudo_audit.json").read_text(encoding="utf-8"))
    rows = verified_rows(directory, audit, sheet)
    selection = json.loads((BUILD_ADAPTATION / "selection.json").read_text(encoding="utf-8"))
    binary = [(row, LABELS[fields["sentiment"]]) for row, fields in rows if fields["sentiment"] in LABELS]
    sentiment_results = None
    if len({value for _, value in binary}) == 2:
        if checksum(DEFAULT_RUN / "pipeline.joblib") != selection["reference_sha256"]:
            raise ValueError("La référence Allociné a changé.")
        models = {"allocine": load_pipeline(DEFAULT_RUN)}
        for name, expected in selection["candidate_sha256"].items():
            models[name] = load_verified(BUILD_ADAPTATION / name / "pipeline.joblib", expected)
        sentiment_results = {}
        for name, model in models.items():
            metrics, errors = scores(model, [row for row, _ in binary], np.asarray([y for _, y in binary]))
            sentiment_results[name] = {"metrics": metrics, "errors": errors}
    manifest = read_manifest(BUILD_THEMES)
    model = load_verified(BUILD_THEMES / "pipeline.joblib", manifest["artifact_sha256"])
    write_json(output, {
        "label_origin": "human_review_supplied_by_user",
        "review_sheet_sha256": checksum(sheet),
        "sampling": "Stratified subset of the commercial test, not the entire test.",
        "rows": len(rows), "sentiment_counts": dict(Counter(labels["sentiment"] for _, labels in rows)),
        "binary_rows": len(binary), "sentiment": sentiment_results,
        "themes": compare(rows, model, manifest["themes"], manifest["thresholds"]),
    })
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=OUTPUT)
    parser.add_argument("--human-review", type=Path, required=True)
    args = parser.parse_args()
    try:
        evaluate(args.directory, args.human_review, args.directory / "audit_pseudo_v1" / "human_results.json")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
