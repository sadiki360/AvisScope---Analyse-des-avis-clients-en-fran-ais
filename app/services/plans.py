from dataclasses import dataclass
from datetime import UTC, datetime
from os import environ

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Brand, Membership, Organization, Review, User
from app.services.access import lock_organization
from app.services.organizations import organization_query


@dataclass(frozen=True)
class Plan:
    label: str
    monthly_reviews: int
    features: frozenset[str]


FEATURE_LABELS = {
    "sentiment": "Analyse du sentiment",
    "themes": "Classification par thème",
    "alerts": "Alertes sur les avis négatifs",
    "responses": "Propositions de réponses",
    "multiple_brands": "Plusieurs marques",
}
PLANS = {
    "free": Plan("Gratuit", 1_000, frozenset({"sentiment"})),
    "pro": Plan("Pro", 50_000, frozenset(FEATURE_LABELS)),
}


def require_feature(plan: str, feature: str) -> None:
    if feature not in PLANS[plan].features:
        raise HTTPException(403, "Cette fonctionnalité est réservée au plan Pro.")


def create_brand(db: Session, organization: Organization, name: str) -> None:
    """Ajoute une marque après verrouillage de l’organisation par l’appelant."""
    if db.scalar(organization_query(Brand, organization.id).limit(1)) is not None:
        require_feature(organization.plan, "multiple_brands")
    db.add(Brand(organization_id=organization.id, name=name))


def set_plan(db: Session, organization_id: int, plan: str) -> None:
    """Change le plan après contrôle de l’autorisation par l’appelant."""
    if plan not in PLANS:
        raise ValueError("Plan inconnu.")
    organization = lock_organization(db, organization_id)
    if plan == "free":
        scoped = organization_query(Brand, organization_id).subquery()
        if db.scalar(select(func.count()).select_from(scoped)) > 1:
            raise HTTPException(409, "Le plan Gratuit accepte une seule marque.")
    organization.plan = plan


def matches_privileged_email(user: User) -> bool:
    email = environ.get("AVISSCOPE_PRIVILEGED_EMAIL", "").strip().casefold()
    return bool(email) and user.email.strip().casefold() == email


def can_manage_privileged_plan(user: User, actor: Membership) -> bool:
    account_id = environ.get("AVISSCOPE_PRIVILEGED_USER_ID", "").strip()
    return (
        account_id == str(user.id) and user.id == actor.user_id
        and actor.role == "owner" and matches_privileged_email(user)
    )


def queue_theme_backfill(db: Session, organization_id: int) -> None:
    """Réinscrit uniquement les avis terminés qui n’ont jamais reçu de modèle de thèmes."""
    db.execute(update(Review).where(
        Review.organization_id == organization_id,
        Review.status == "completed",
        Review.themes_model_version.is_(None),
    ).values(
        status="pending", analysis_attempts=0, analysis_epoch=Review.analysis_epoch + 1,
        analysis_error=None, analysis_next_at=datetime.now(UTC),
    ))
