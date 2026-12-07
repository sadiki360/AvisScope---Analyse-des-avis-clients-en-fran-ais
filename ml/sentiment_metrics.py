"""Binary classification and reliability metrics for Allociné."""

import numpy as np
from sklearn.metrics import (
    accuracy_score, brier_score_loss, confusion_matrix, log_loss, precision_recall_fscore_support,
)


def measure(y, predicted, probability=None) -> dict:
    labels = [0, 1]
    precision, recall, f1, support = precision_recall_fscore_support(
        y, predicted, labels=labels, zero_division=0,
    )
    result = {
        "rows": len(y),
        "accuracy": float(accuracy_score(y, predicted)),
        "precision_macro": float(precision.mean()),
        "recall_macro": float(recall.mean()),
        "f1_macro": float(f1.mean()),
        "per_class": {
            name: dict(precision=float(precision[i]), recall=float(recall[i]),
                       f1=float(f1[i]), support=int(support[i]))
            for i, name in enumerate(("negative", "positive"))
        },
        "confusion_matrix": confusion_matrix(y, predicted, labels=labels).tolist(),
        "calibration": None,
    }
    if probability is not None:
        steps = 10
        indices = np.minimum((probability * steps).astype(int), steps - 1)
        bins = []
        for index in range(steps):
            mask = indices == index
            count = int(mask.sum())
            if count:
                bins.append({
                    "bin": index, "rows": count, "mean_probability": float(probability[mask].mean()),
                    "positive_fraction": float(np.asarray(y)[mask].mean()),
                })
        result["calibration"] = {
            "positive_brier": float(brier_score_loss(y, probability, pos_label=1)),
            "log_loss": float(log_loss(y, probability, labels=labels)),
            "ece_10_equal_width": sum(
                row["rows"] * abs(row["mean_probability"] - row["positive_fraction"])
                for row in bins
            ) / len(y),
            "bins": bins,
        }
    return result
