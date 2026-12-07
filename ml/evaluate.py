"""Evaluate the frozen local sentiment artifact on the official Allociné test."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path
from time import perf_counter

import joblib
import matplotlib
import numpy as np
from threadpoolctl import threadpool_limits

from ml.allocine import DATA_DIR, config, load_local, write_json
from ml.sentiment_metrics import measure
from ml.train_sentiment import DEFAULT_RUN


def evaluate(directory: Path) -> dict:
    report = json.loads((directory / "validation.json").read_text(encoding="utf-8"))
    model_file = directory / "pipeline.joblib"
    with model_file.open("rb") as file:
        if file_digest(file, "sha256").hexdigest() != report["artifact_sha256"]:
            raise ValueError("Frozen pipeline checksum mismatch.")
    data, provenance = load_local(DATA_DIR, config())
    if (provenance["revision"], provenance["files"]) != (report["revision"], report["dataset_files"]):
        raise ValueError("Frozen pipeline and dataset provenance do not match.")
    pipeline = joblib.load(model_file)
    test = list(data["test"]["review"])
    y = np.asarray(data["test"]["label"], dtype=np.int8)
    seen = set(data["train"]["review"])
    seen.update(data["validation"]["review"])
    clean = np.asarray([text not in seen for text in test], dtype=bool)
    start = perf_counter()
    predicted = pipeline.predict(test)
    predict_seconds = perf_counter() - start
    probability = None
    probability_seconds = None
    if hasattr(pipeline, "predict_proba"):
        start = perf_counter()
        probability = pipeline.predict_proba(test)[:, list(pipeline.classes_).index(1)]
        probability_seconds = perf_counter() - start
    result = {
        "revision": provenance["revision"], "artifact_sha256": report["artifact_sha256"],
        "official": measure(y, predicted, probability),
        "without_exact_overlap": measure(y[clean], predicted[clean], None if probability is None else probability[clean]),
        "excluded_rows": int((~clean).sum()), "prediction_seconds": predict_seconds,
        "probability_seconds": probability_seconds,
    }
    write_json(directory / "test.json", result)
    make_figures(directory, report, result)
    return result


def make_figures(directory: Path, report: dict, result: dict) -> None:
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import ConfusionMatrixDisplay

    families = {}
    for row in sorted(report["candidates"], key=lambda x: -x["validation"]["f1_macro"]):
        families.setdefault(row["family"], row)
    names = {"dummy": "Majoritaire", "nb": "Naive Bayes", "logistic": "Régression logistique", "svc": "LinearSVC"}
    figure, axis = plt.subplots(figsize=(7, 3.8), layout="constrained")
    family_names = [names[family] for family in families]
    values = [row["validation"]["f1_macro"] for row in families.values()]
    bars = axis.barh(family_names, values, color="#16765d")
    axis.bar_label(bars, fmt="%.3f", padding=4)
    axis.set(xlim=(0, 1), xlabel="F1 macro", title="Meilleure configuration par famille sur validation")
    axis.invert_yaxis()
    figure.savefig(directory / "validation_f1.png", dpi=150)
    plt.close(figure)

    figure, axes = plt.subplots(2, 3, figsize=(11, 7), layout="constrained")
    plots = [(f"{names[key]} · validation", row["validation"]) for key, row in families.items()]
    plots.extend([("Modèle retenu · test officiel", result["official"]),
                  ("Modèle retenu · test sans chevauchement", result["without_exact_overlap"])])
    for axis, (title, metrics) in zip(axes.flat, plots, strict=True):
        ConfusionMatrixDisplay(
            np.asarray(metrics["confusion_matrix"]), display_labels=["Négatif", "Positif"]
        ).plot(ax=axis, cmap="Greens", colorbar=False, values_format="d")
        axis.set(title=title, xlabel="Prédit", ylabel="Réel")
    figure.savefig(directory / "confusion_matrices.png", dpi=150)
    plt.close(figure)

    figure, axis = plt.subplots(figsize=(7, 5), layout="constrained")
    axis.plot([0, 1], [0, 1], "--", color="gray", label="Calibration parfaite")
    for name, metrics in plots:
        calibration = metrics["calibration"]
        if calibration:
            bins = calibration["bins"]
            axis.plot([row["mean_probability"] for row in bins],
                      [row["positive_fraction"] for row in bins], "o-", label=name)
    axis.set(xlabel="Probabilité moyenne de la classe positive",
             ylabel="Fréquence positive observée", xlim=(0, 1), ylim=(0, 1), title="Diagrammes de fiabilité")
    axis.legend(fontsize=8)
    figure.savefig(directory / "calibration.png", dpi=150)
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=DEFAULT_RUN)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        result = evaluate(args.run)
    print(f"Official test macro F1: {result['official']['f1_macro']:.6f}")
    print(f"Without exact overlap: {result['without_exact_overlap']['f1_macro']:.6f} "
          f"({result['excluded_rows']} rows excluded)")


if __name__ == "__main__":
    main()
