"""Train and freeze a multilabel theme detector on independently annotated reviews."""

import argparse
from collections import Counter
import re
from pathlib import Path

import numpy as np
from sklearn.metrics import f1_score, multilabel_confusion_matrix, precision_recall_fscore_support
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import MultiLabelBinarizer
from threadpoolctl import threadpool_limits

from ml.allocine import ROOT, write_json
from ml.artifact_io import load_verified, read_manifest, save_pipeline
from ml.commercial_annotations import THEMES, annotated_splits, corpus, provenance
from ml.models_sentiment import estimator, vectorizer
from ml.prepare_commercial import OUTPUT, SEED, THEMES as CUES
from ml.preprocessing import normalize_text

DEFAULT_OUTPUT = ROOT / "artifacts" / "themes" / "commercial-v1"
THRESHOLDS = np.arange(1, 10) / 10


def keywords(text):
    text = normalize_text(text)
    return [theme for theme in THEMES if re.search(r"\b(?:" + CUES[theme] + r")\b", text)]


def labels_for(rows, supported):
    allowed = set(supported)
    return MultiLabelBinarizer(classes=supported).fit_transform([
        [k for k, value in labels.items() if k in allowed and value == "1"] for _, labels in rows
    ])


def probabilities(pipeline, texts, supported):
    scores = pipeline.predict_proba(texts)
    return scores[:, -1:] if len(supported) == 1 else scores


def choose_thresholds(y, probabilities_):
    return [
        float(max(THRESHOLDS, key=lambda t: (
            f1_score(y[:, column], probabilities_[:, column] >= t, zero_division=0),
            -abs(t - .5), t,
        ))) for column in range(y.shape[1])
    ]


def metrics(y, predicted, supported):
    summary = {}
    single = len(supported) == 1
    options = {"labels": [1]} if single else {}
    if single:
        y, predicted = y.ravel(), predicted.ravel()
    for average in ("micro", "macro"):
        p, r, f1, _ = precision_recall_fscore_support(y, predicted, average=average, zero_division=0, **options)
        summary[average] = {"precision": float(p), "recall": float(r), "f1": float(f1)}
    precision, recall, f1, counts = precision_recall_fscore_support(
        y, predicted, average=None, zero_division=0, **options
    )
    matrices = multilabel_confusion_matrix(y, predicted, **options)
    summary["per_theme"] = {
        name: {"precision": float(precision[i]), "recall": float(recall[i]), "f1": float(f1[i]),
               "positive_support": int(counts[i]), "confusion_matrix": matrices[i].tolist()}
        for i, name in enumerate(supported)
    }
    return summary


def compare(rows, model, supported, thresholds):
    texts = [row["text"] for row, _ in rows]
    y = labels_for(rows, supported)
    rules = MultiLabelBinarizer(classes=supported).fit_transform([
        [theme for theme in keywords(text) if theme in supported] for text in texts
    ])
    predicted = probabilities(model, texts, supported) >= thresholds
    return {"pipeline": metrics(y, predicted, supported), "keywords": metrics(y, rules, supported)}


def require_complete(rows, total, name):
    if not rows or len(rows) != total:
        raise ValueError(f"{name} : {len(rows)}/{total} avis aux quatre thèmes renseignés.")


def train(directory, annotation, output, splits, sizes):
    train_rows, validation = splits["train"], splits["validation"]
    require_complete(train_rows, sizes["train"], "train")
    require_complete(validation, sizes["validation"], "validation")
    support = {
        theme: {
            split: {label: sum(values[theme] == label for _, values in rows) for label in ("0", "1")}
            for split, rows in (("train", train_rows), ("validation", validation))
        } for theme in THEMES
    }
    supported = [
        theme for theme in THEMES if min(support[theme]["train"].values()) >= 10
        and min(support[theme]["validation"].values()) >= 5
    ]
    if not supported:
        raise ValueError(f"Aucun thème avec assez d’exemples positifs et négatifs : {support}")
    model = Pipeline([
        ("tfidf", vectorizer("word", min_df=1)),
        ("classifier", OneVsRestClassifier(estimator("logistic", 1, SEED), n_jobs=1)),
    ])
    model.fit([row["text"] for row, _ in train_rows], labels_for(train_rows, supported))
    thresholds = choose_thresholds(
        labels_for(validation, supported),
        probabilities(model, [row["text"] for row, _ in validation], supported),
    )
    save_pipeline(output, model, {
        "kind": "themes", "themes": supported, "thresholds": thresholds,
        "unsupported_themes": [theme for theme in THEMES if theme not in supported],
        "support_train_validation": support, "seed": SEED,
        "hyperparameters": {"C": 1, "threshold_grid": THRESHOLDS.tolist()},
        "commercial_inputs": provenance(directory, annotation, THEMES),
        "validation": compare(validation, model, supported, thresholds),
    })
    print("Thèmes entraînés :", ", ".join(supported))


def evaluate(directory, annotation, output, splits, sizes):
    manifest = read_manifest(output)
    if manifest["commercial_inputs"] != provenance(directory, annotation, THEMES):
        raise ValueError("Corpus, partitions ou annotations train/validation modifiés depuis l’entraînement.")
    test = splits["test"]
    require_complete(test, sizes["test"], "test")
    model = load_verified(output / "pipeline.joblib", manifest["artifact_sha256"])
    write_json(output / "test.json", {
        "rows": len(test), "review_ids": [row["review_id"] for row, _ in test],
        "test_inputs": provenance(directory, annotation, THEMES, evaluation=True),
        "unsupported_themes": manifest["unsupported_themes"],
        **compare(test, model, manifest["themes"], manifest["thresholds"]),
    })
    print("Évaluation écrite dans", output / "test.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("train", "evaluate"))
    parser.add_argument("--directory", type=Path, default=OUTPUT)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    annotation = args.annotations or args.directory / "annotations_a.csv"
    try:
        sizes = Counter(corpus(args.directory)[1].values())
        splits = annotated_splits(args.directory, annotation, THEMES)
        with threadpool_limits(limits=1):
            operation = train if args.mode == "train" else evaluate
            operation(args.directory, annotation, args.output, splits, sizes)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
