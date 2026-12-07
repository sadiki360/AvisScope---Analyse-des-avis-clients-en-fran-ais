from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib import import_module
import logging
from os import environ
from typing import Literal, Protocol

from sqlalchemy import delete, select

from app.database import get_session_factory
from app.models import Organization, Review, ReviewTheme, Theme
from app.services.plans import PLANS

MAX_ATTEMPTS = 3
JOB_TIMEOUT = 60
LEASE = timedelta(seconds=120)
ML_ANALYZER = "worker.ml_analyzer:analyze"
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AnalysisResult:
    sentiment: Literal["positive", "negative"]
    probability: float
    sentiment_version: str | None = None
    themes: tuple[str, ...] = ()
    themes_version: str | None = None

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


def process_review(organization_id: int, review_id: int, generation: int, epoch: int = 0) -> str:
    factory = get_session_factory()
    query = review_lock(organization_id, review_id)
    analyzer_path = environ.get("REVIEW_ANALYZER", "").strip()
    with factory.begin() as db:
        review = db.scalar(query)
        now = datetime.now(UTC)
        if (
            review is None or review.status not in {"pending", "processing"}
            or review.analysis_epoch != epoch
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
        wants_themes = "themes" in PLANS[db.get(Organization, organization_id).plan].features

    try:
        analyzer = load_analyzer(analyzer_path)
        result = (
            analyzer(review_text, themes=wants_themes)
            if analyzer_path == ML_ANALYZER else analyzer(review_text)
        )
        if not isinstance(result, AnalysisResult):
            raise TypeError("L’analyseur doit retourner AnalysisResult.")
    except Exception as error:
        logger.warning("Analyse %s/%s : %s", organization_id, review_id, type(error).__name__)
        result = None

    with factory.begin() as db:
        organization = (
            db.scalar(select(Organization).where(Organization.id == organization_id).with_for_update())
            if result is not None else None
        )
        review = db.scalar(query)
        if (
            review is None or review.status != "processing" or review.analysis_epoch != epoch
            or review.analysis_attempts != generation + 1
        ):
            return "ignored"
        if result is not None:
            features = PLANS[organization.plan].features
            if analyzer_path == ML_ANALYZER and "themes" in features and not result.themes_version:
                # The plan changed during inference. Requeue with the current capabilities.
                review.status = "pending"
                review.analysis_next_at = datetime.now(UTC)
                review.analysis_attempts = 0
                review.analysis_epoch += 1
                return "pending"
            review.sentiment = result.sentiment
            review.probability = result.probability
            review.status = "completed"
            review.analyzed_at = datetime.now(UTC)
            review.sentiment_model_version = result.sentiment_version
            review.analysis_error = None
            review.analysis_next_at = None
            review.themes_model_version = result.themes_version if "themes" in features else None
            db.execute(delete(ReviewTheme).where(
                ReviewTheme.organization_id == organization_id, ReviewTheme.review_id == review_id,
            ))
            theme_ids = list(db.scalars(select(Theme.id).where(
                Theme.organization_id == organization_id, Theme.name.in_(result.themes),
            ))) if "themes" in features else []
            db.add_all(ReviewTheme(organization_id=organization_id, review_id=review_id, theme_id=theme_id)
                       for theme_id in theme_ids)
            if "alerts" in features:
                from app.services.intelligence import evaluate_alerts

                evaluate_alerts(db, review, theme_ids)
        else:
            review.analysis_error = "analysis_failed"
            review.status = "failed" if review.analysis_attempts >= MAX_ATTEMPTS else "pending"
            review.analysis_next_at = (
                None if review.status == "failed"
                else datetime.now(UTC) + timedelta(seconds=15 * review.analysis_attempts)
            )
        return review.status
