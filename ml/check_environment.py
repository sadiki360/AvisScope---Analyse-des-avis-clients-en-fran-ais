"""Check local ML imports and configuration without data or training."""

import sys
import tomllib
from importlib import import_module
from pathlib import Path


def main() -> None:
    print(f"Python {sys.version.split()[0]}")
    for name in ("numpy", "scipy", "sklearn", "joblib", "datasets", "pandas", "pyarrow"):
        module = import_module(name)
        print(f"{name} {module.__version__}")

    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.multiclass import OneVsRestClassifier
    from sklearn.pipeline import Pipeline

    config_path = Path(__file__).parent / "config" / "baseline.toml"
    with config_path.open("rb") as file:
        config = tomllib.load(file)
    seed = config["experiment"]["seed"]
    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer()),
        ("classifier", OneVsRestClassifier(LogisticRegression(random_state=seed))),
    ])
    print(f"{type(pipeline).__name__} | CPU | seed={seed}")


if __name__ == "__main__":
    main()
