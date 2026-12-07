"""Select a sentiment pipeline using only Allociné train and validation."""

import argparse
from collections import defaultdict
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import tomllib
from time import perf_counter
import warnings

import joblib
import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.pipeline import Pipeline
from threadpoolctl import threadpool_limits

from ml.allocine import DATA_DIR, ROOT, config, load_local, write_json
from ml.models_sentiment import VARIANTS, estimator, vectorizer
from ml.sentiment_metrics import measure

DEFAULT_RUN = ROOT / "artifacts" / "sentiment" / "baseline-42"
GRID = {"nb": (0.1, 0.5), "logistic": (1.0, 4.0), "svc": (0.5, 1.0)}


def train_conflicts(texts, labels) -> list[dict]:
    joined = defaultdict(lambda: defaultdict(list))
    for index, (text, label) in enumerate(zip(texts, labels, strict=True)):
        joined[text][int(label)].append(index)
    return [
        {"text_sha256": sha256(text.encode("utf-8")).hexdigest(), "indices_by_label": dict(rows)}
        for text, rows in joined.items() if len(rows) > 1
    ]


def benchmark(model, x_train, x_validation, y_train, y_validation) -> dict:
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always", ConvergenceWarning)
        start = perf_counter()
        model.fit(x_train, y_train)
        fit_seconds = perf_counter() - start
    start = perf_counter()
    prediction = model.predict(x_validation)
    predict_seconds = perf_counter() - start
    probability = model.predict_proba(x_validation)[:, list(model.classes_).index(1)] if hasattr(
        model, "predict_proba"
    ) else None
    return {
        "validation": measure(y_validation, prediction, probability),
        "classifier_fit_seconds": fit_seconds, "classifier_predict_seconds": predict_seconds,
        "convergence_warnings": [str(w.message) for w in captured if issubclass(w.category, ConvergenceWarning)],
    }


def train(directory: Path) -> dict:
    if directory.exists():
        raise FileExistsError(f"Run already exists: {directory}")
    with (ROOT / "config/baseline.toml").open("rb") as file:
        seed = tomllib.load(file)["experiment"]["seed"]
    dataset, provenance = load_local(DATA_DIR, config())
    texts = list(dataset["train"]["review"])
    validation = list(dataset["validation"]["review"])
    y_train = np.asarray(dataset["train"]["label"], dtype=np.int8)
    y_validation = np.asarray(dataset["validation"]["label"], dtype=np.int8)

    dummy = estimator("dummy", None, seed)
    baseline = {"family": "dummy", "features": None, "parameter": None,
                "vectorizer_fit_seconds": 0.0, "validation_transform_seconds": 0.0,
                **benchmark(dummy, texts, validation, y_train, y_validation)}
    results = [baseline]
    winner = baseline
    pipeline = Pipeline([("classifier", dummy)])

    def rank(row):
        return (
            row["validation"]["f1_macro"],
            -row["classifier_predict_seconds"] - row["validation_transform_seconds"],
        )

    for variant in VARIANTS:
        features = vectorizer(variant)
        start = perf_counter()
        x_train = features.fit_transform(texts)
        tfidf_seconds = perf_counter() - start
        start = perf_counter()
        x_validation = features.transform(validation)
        transform_seconds = perf_counter() - start
        print(f"{variant}: {x_train.shape}, {x_train.nnz} train features in {tfidf_seconds:.2f}s", flush=True)
        for family, grid in GRID.items():
            for value in grid:
                model = estimator(family, value, seed)
                result = {
                    "family": family, "features": variant, "parameter": value,
                    "vectorizer_fit_seconds": tfidf_seconds,
                    "validation_transform_seconds": transform_seconds,
                    **benchmark(model, x_train, x_validation, y_train, y_validation),
                }
                results.append(result)
                print(f"{family} {value} {variant}: F1 macro={result['validation']['f1_macro']:.6f}", flush=True)
                if rank(result) > rank(winner):
                    winner = result
                    pipeline = Pipeline([("tfidf", features), ("classifier", model)])
        del x_train, x_validation

    directory.mkdir(parents=True)
    artifact = directory / "pipeline.joblib"
    joblib.dump(pipeline, artifact, compress=3)
    with artifact.open("rb") as file:
        import hashlib
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    report = {
        "seed": seed, "threads": 1, "dataset": provenance["dataset"],
        "revision": provenance["revision"], "split_sizes": provenance["partitions"],
        "dataset_files": provenance["files"], "versions": {
            name: version(name) for name in ("scikit-learn", "numpy", "scipy", "joblib", "datasets")
        },
        "selection": "validation macro F1; validation prediction time breaks exact ties",
        "winner": winner, "candidates": results, "artifact_sha256": digest,
        "artifact_bytes": artifact.stat().st_size, "train_conflicting_labels": train_conflicts(texts, y_train),
    }
    write_json(directory / "validation.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=DEFAULT_RUN)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        report = train(args.run)
    winner = report["winner"]
    print(f"Frozen: {winner['family']} / {winner['features']} / {winner['parameter']}")


if __name__ == "__main__":
    main()
