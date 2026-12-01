from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib import import_module
from os import environ
from typing import Literal, Protocol

from sqlalchemy import select

from app.database import get_session_factory
from app.models import Review

MAX_ATTEMPTS = 3
JOB_TIMEOUT = 60
LEASE = timedelta(seconds=120)


@dataclass(frozen=True)
class AnalysisResult:
    sentiment: Literal["positive", "negative"]
    probability: float

    def __post_init__(self):
        if self.sentiment not in {"positive", "negative"} or not 0 <= self.probability <= 1:
            raise ValueError("Résultat d’analyse invalide.")


class Analyzer(Protocol):
    def __call__(self, text: str) -> AnalysisResult: ...


def load_analyzer(path: str) -> Analyzer:
    module, function = path.split(":", 1)
    return getattr(import_module(module), function)


def review_lock(organization_id: int, review_id: int):
    return select(Review).where(
        Review.organization_id == organization_id, Review.id == review_id
    ).with_for_update()


def process_review(organization_id: int, review_id: int, generation: int) -> str:
    factory = get_session_factory()
    query = review_lock(organization_id, review_id)
    analyzer_path = environ.get("REVIEW_ANALYZER", "").strip()
    with factory.begin() as db:
        review = db.scalar(query)
        now = datetime.now(UTC)
        if (
            review is None or review.status not in {"pending", "processing"}
            or review.analysis_attempts != generation
            or (review.analysis_next_at is not None and review.analysis_next_at > now)
        ):
            return "ignored"
        if generation >= MAX_ATTEMPTS:
            review.status = "failed"
            review.analysis_error = "worker_interrupted"
            review.analysis_next_at = None
            return "failed"
        if not analyzer_path:
            review.status = "pending"
            review.analysis_next_at = None
            return "pending"
        review.status = "processing"
        review.analysis_attempts = generation + 1
        review.analysis_next_at = now + LEASE
        review_text = review.text

    try:
        result = load_analyzer(analyzer_path)(review_text)
        if not isinstance(result, AnalysisResult):
            raise TypeError("L’analyseur doit retourner AnalysisResult.")
    except Exception:
        result = None

    with factory.begin() as db:
        review = db.scalar(query)
        if review is None or review.status != "processing" or review.analysis_attempts != generation + 1:
            return "ignored"
        if result is not None:
            review.sentiment = result.sentiment
            review.probability = result.probability
            review.status = "completed"
            review.analysis_error = None
            review.analysis_next_at = None
        else:
            review.analysis_error = "analysis_failed"
            review.status = "failed" if review.analysis_attempts >= MAX_ATTEMPTS else "pending"
            review.analysis_next_at = (
                None if review.status == "failed"
                else datetime.now(UTC) + timedelta(seconds=15 * review.analysis_attempts)
            )
        return review.status
