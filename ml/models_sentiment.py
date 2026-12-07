"""CPU TF-IDF feature candidates and sentiment estimators."""

from numpy import float32
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB
from sklearn.svm import LinearSVC

from ml.preprocessing import normalize_text

VARIANTS = {
    "word": dict(analyzer="word", ngram_range=(1, 2), min_df=4, max_features=60_000,
                 token_pattern=r"(?u)\b\w+\b|[!?]+"),
    "char": dict(analyzer="char_wb", ngram_range=(3, 4), min_df=8, max_features=35_000),
}


def vectorizer(variant: str, **overrides) -> TfidfVectorizer:
    options = VARIANTS[variant] | overrides
    return TfidfVectorizer(preprocessor=normalize_text, dtype=float32, sublinear_tf=True, **options)


def estimator(family: str, value: float | None, seed: int):
    if family == "dummy":
        return DummyClassifier(strategy="most_frequent", random_state=seed)
    if family == "nb":
        return MultinomialNB(alpha=value)
    if family == "logistic":
        return LogisticRegression(C=value, solver="liblinear", max_iter=600, random_state=seed)
    if family == "svc":
        return LinearSVC(C=value, dual=False, max_iter=2_000, random_state=seed)
    raise ValueError(f"Unknown family: {family}")
