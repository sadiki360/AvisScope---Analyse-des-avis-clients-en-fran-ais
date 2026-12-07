"""Freeze domain adaptation candidates on validation, then evaluate the same commercial test."""

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from sklearn.pipeline import Pipeline
from threadpoolctl import threadpool_limits

from ml.allocine import DATA_DIR, ROOT, config, load_local, write_json
from ml.artifact_io import checksum, load_verified, read_manifest, save_pipeline
from ml.commercial_annotations import annotated_splits, corpus, provenance
from ml.models_sentiment import estimator, vectorizer
from ml.predict_sentiment import DEFAULT_RUN, load_pipeline
from ml.prepare_commercial import OUTPUT, SEED
from ml.sentiment_metrics import measure

DEFAULT_OUTPUT = ROOT / "artifacts" / "adaptation" / "commercial-v1"
LABELS = {"negative": 0, "positive": 1}
FIELDS = ("sentiment",)


def ready(rows, expected, partition, minimum):
    if len(rows) != expected:
        raise ValueError(f"{partition} : {len(rows)}/{expected} sentiments annotés. Complétez cette partition.")
    counts = Counter(labels["sentiment"] for _, labels in rows)
    if min(counts[label] for label in LABELS) < minimum:
        raise ValueError(f"{partition} : au moins {minimum} avis par classe binaire sont requis. {dict(counts)}")
    pairs = [(row, LABELS[labels["sentiment"]]) for row, labels in rows if labels["sentiment"] in LABELS]
    return [row for row, _ in pairs], np.array([label for _, label in pairs]), dict(counts)


def scores(model, rows, y):
    texts = [row["text"] for row in rows]
    posterior = model.predict_proba(texts)
    classes = list(model.classes_)
    predictions = np.asarray(classes)[posterior.argmax(axis=1)]
    result = measure(y, predictions, posterior[:, classes.index(1)])
    errors = [
        {"review_id": row["review_id"], "actual": int(actual), "predicted": int(predicted),
         "positive_probability": float(probability)}
        for row, actual, predicted, probability in zip(
            rows, y, predictions, posterior[:, classes.index(1)], strict=True
        ) if actual != predicted
    ]
    return result, errors


def pipeline(c):
    return Pipeline([("tfidf", vectorizer("word", min_df=1)),
                     ("classifier", estimator("logistic", c, SEED))])


def source_sample():
    data, manifest = load_local(DATA_DIR, config())
    split = data["train"]
    labels = np.asarray(split["label"])
    rng = np.random.default_rng(SEED)
    indices = sorted(int(index) for label in LABELS.values() for index in
                     rng.choice(np.flatnonzero(labels == label), 10_000, replace=False))
    return list(split.select(indices)["review"]), labels[indices], manifest["revision"]


def choose(directory, annotations, reference, output, splits, sizes):
    train_rows, y_train, train_counts = ready(splits["train"], sizes["train"], "train", 10)
    validation, y_validation, validation_counts = ready(splits["validation"], sizes["validation"], "validation", 5)
    reference_model = load_pipeline(reference)
    source_texts, y_source, revision = source_sample()
    train_texts = [row["text"] for row in train_rows]
    metadata = {
        "commercial_inputs": provenance(directory, annotations, FIELDS), "allocine_revision": revision,
        "sentiments": LABELS, "seed": SEED, "class_counts": {"train": train_counts, "validation": validation_counts},
    }
    validation_results = {"allocine": scores(reference_model, validation, y_validation)[0]}
    candidates = []
    best = {}
    for strategy in ("commercial", "combined"):
        for c in (1, 4):
            for ratio in ((None,) if strategy == "commercial" else (.5, 1., 2.)):
                model = pipeline(c)
                texts, target = train_texts, y_train
                options = {}
                if ratio is not None:
                    texts = source_texts + train_texts
                    target = np.concatenate((y_source, y_train))
                    options["classifier__sample_weight"] = np.concatenate((
                        np.ones(len(y_source)), np.full(len(y_train), ratio * len(y_source) / len(y_train))
                    ))
                model.fit(texts, target, **options)
                validation_result, _ = scores(model, validation, y_validation)
                params = {"C": c, "commercial_to_allocine_weight_mass": ratio}
                candidates.append({"strategy": strategy, **params, "validation": validation_result})
                if strategy not in best or validation_result["f1_macro"] > best[strategy][0]["f1_macro"]:
                    best[strategy] = validation_result, params, model

    output.mkdir(parents=True, exist_ok=False)
    for strategy, (metrics, params, model) in best.items():
        validation_results[strategy] = metrics
        save_pipeline(output / strategy, model, {
            **metadata, "kind": "sentiment", "hyperparameters": params, "validation": metrics,
        })
    winner = max(validation_results, key=lambda key: validation_results[key]["f1_macro"])
    write_json(output / "selection.json", {
        **metadata, "winner": winner, "validation": validation_results, "candidates": candidates,
        "reference_sha256": checksum(reference / "pipeline.joblib"),
        "candidate_sha256": {
            strategy: checksum(output / strategy / "pipeline.joblib") for strategy in best
        },
    })
    print(f"Choix figé en validation : {winner}.")


def evaluate(directory, annotations, reference, output, splits, sizes):
    selection = json.loads((output / "selection.json").read_text(encoding="utf-8"))
    if selection["commercial_inputs"] != provenance(directory, annotations, FIELDS):
        raise ValueError("Corpus, partitions ou annotations train/validation modifiés depuis la sélection.")
    rows, y, counts = ready(splits["test"], sizes["test"], "test", 5)
    if selection["reference_sha256"] != checksum(reference / "pipeline.joblib"):
        raise ValueError("Le modèle de référence a changé.")
    models = {"allocine": load_pipeline(reference)}
    for strategy in ("commercial", "combined"):
        path = output / strategy
        manifest = read_manifest(path)
        expected = selection["candidate_sha256"][strategy]
        if manifest["artifact_sha256"] != expected:
            raise ValueError(f"L’artefact {strategy} ne correspond pas à la sélection figée.")
        models[strategy] = load_verified(path / "pipeline.joblib", expected)
    results = {}
    for name, model in models.items():
        metrics, errors = scores(model, rows, y)
        results[name] = {"metrics": metrics, "errors": errors}
    write_json(output / "test.json", {
        "winner_selected_on_validation": selection["winner"], "class_counts": counts,
        "test_inputs": provenance(directory, annotations, FIELDS, evaluation=True),
        "artifact_sha256": {"allocine": selection["reference_sha256"], **selection["candidate_sha256"]},
        "review_ids": [row["review_id"] for row in rows], "strategies": results,
    })
    print("Évaluation écrite dans", output / "test.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("train", "evaluate"))
    parser.add_argument("--directory", type=Path, default=OUTPUT)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--reference", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    annotation = args.annotations or args.directory / "annotations_a.csv"
    try:
        sizes = Counter(corpus(args.directory)[1].values())
        splits = annotated_splits(args.directory, annotation, FIELDS)
        with threadpool_limits(limits=1):
            operation = choose if args.mode == "train" else evaluate
            operation(args.directory, annotation, args.reference, args.output, splits, sizes)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
