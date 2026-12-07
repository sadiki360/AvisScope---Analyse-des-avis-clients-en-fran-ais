"""Report commercial agreement with one semantic pseudo-annotator."""

import argparse
from pathlib import Path
import json

import numpy as np

from ml.adapt_sentiment import FIELDS
from ml.allocine import ROOT, write_json
from ml.artifact_io import checksum, read_manifest
from ml.audit_pseudo_labels import prepare
from ml.commercial_annotations import THEMES, provenance
from ml.prepare_commercial import OUTPUT

DEFAULT_REPORT = ROOT / "artifacts" / "phase8" / "pseudo-v1"
BUILD_ADAPTATION = ROOT / "artifacts" / "adaptation" / "pseudo-v1"
BUILD_THEMES = ROOT / "artifacts" / "themes" / "pseudo-v1"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def figures(output, selection, sentiment, themes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import ConfusionMatrixDisplay

    keys = ["allocine", "commercial", "combined"]
    labels = ["Allociné", "Commercial", "Combiné"]
    width = .35

    def bars(axis, first, second, names, legend):
        pos = np.arange(len(names))
        for shift, values, label, color in (
            (-width / 2, first, legend[0], "#16765d"), (width / 2, second, legend[1], "#44699a")
        ):
            track = axis.bar(pos + shift, values, width, label=label, color=color)
            axis.bar_label(track, fmt="%.2f", padding=2)
        axis.set(ylim=(0, 1.13), ylabel="F1", xticks=pos, xticklabels=names)
        axis.legend(loc="upper right")

    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    bars(ax, [selection["validation"][key]["f1_macro"] for key in keys],
         [sentiment["strategies"][key]["metrics"]["f1_macro"] for key in keys],
         labels, ("Validation", "Test"))
    ax.set_title("Sentiment binaire · accord avec des pseudo-labels (F1 macro)")
    fig.savefig(output / "sentiment.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4), layout="constrained")
    keys = list(themes["pipeline"]["per_theme"])
    bars(ax, [themes["pipeline"]["per_theme"][key]["f1"] for key in keys],
         [themes["keywords"]["per_theme"][key]["f1"] for key in keys],
         [key.replace("qualite", "qualité") for key in keys], ("Pipeline", "Mots-clés"))
    ax.set_title("Thèmes · F1 sur le test pseudo-annoté")
    fig.savefig(output / "themes.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(2, len(keys), figsize=(len(keys) * 2.8, 5.6), squeeze=False, layout="constrained")
    for row, strategy in enumerate(("pipeline", "keywords")):
        for column, key in enumerate(keys):
            ConfusionMatrixDisplay(
                np.asarray(themes[strategy]["per_theme"][key]["confusion_matrix"]),
                display_labels=["Absent", "Présent"],
            ).plot(ax=axes[row][column], cmap="Greens", colorbar=False, values_format="d")
            axes[row][column].set(title=f"{strategy} · {key}", xlabel="Prédit", ylabel="Pseudo-label")
    fig.savefig(output / "theme_confusion.png", dpi=150)
    plt.close(fig)


def report(output, directory=OUTPUT, adaptation=BUILD_ADAPTATION, themes=BUILD_THEMES):
    annotations = directory / "annotations_pseudo_v1.csv"
    audit = prepare(directory, annotations, directory / "audit_pseudo_v1")
    selection, sentiment_test = read_json(adaptation / "selection.json"), read_json(adaptation / "test.json")
    theme_manifest, themes_test = read_manifest(themes), read_json(themes / "test.json")
    for manifest, result, fields in (
        (selection, sentiment_test, FIELDS), (theme_manifest, themes_test, THEMES),
    ):
        if manifest["commercial_inputs"] != provenance(directory, annotations, fields):
            raise ValueError("Les pseudo-labels train/validation ne correspondent pas au modèle.")
        if result["test_inputs"] != provenance(directory, annotations, fields, evaluation=True):
            raise ValueError("Les pseudo-labels du test ne correspondent pas au rapport.")
    for strategy, expected in selection["candidate_sha256"].items():
        if checksum(adaptation / strategy / "pipeline.joblib") != expected:
            raise ValueError(f"Empreinte différente pour le modèle {strategy}.")
    if checksum(themes / "pipeline.joblib") != theme_manifest["artifact_sha256"]:
        raise ValueError("Empreinte différente pour le modèle de thèmes.")
    write_json(output / "summary.json", {
        "label_origin": audit["origin"], "independent_human_evaluation": None,
        "pseudo_audit": audit, "sentiment": {"selection": selection, "test": sentiment_test},
        "themes": {"manifest": theme_manifest, "test": themes_test},
    })
    figures(output, selection, sentiment_test, themes_test)
    print(output / "summary.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    report(args.output)


if __name__ == "__main__":
    main()
