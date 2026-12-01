from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Organization, UsageRecord
from app.services.plans import PLANS


class QuotaExceeded(RuntimeError):
    """Le lot dépasserait le quota du mois UTC."""


def monthly_usage(session: Session, organization_id: int) -> int:
    month_start = datetime.now(UTC).date().replace(day=1)
    record = session.get(UsageRecord, (organization_id, month_start))
    return record.review_count if record else 0


def reserve_monthly_reviews(session: Session, organization_id: int, count: int) -> int:
    """Réserve des avis uniques dans la transaction qui enregistre leur import."""
    if count <= 0:
        raise ValueError("Le nombre d’avis à réserver doit être positif.")

    # FOR NO KEY UPDATE sérialise les réservations avec les changements de plan
    # et reste compatible avec le verrou pris par les FK des avis insérés.
    plan = session.execute(
        select(Organization.plan)
        .where(Organization.id == organization_id)
        .with_for_update(key_share=True)
    ).scalar_one()
    limit = PLANS[plan].monthly_reviews
    if count > limit:
        raise QuotaExceeded("Le lot dépasse le quota mensuel.")

    month_start = datetime.now(UTC).date().replace(day=1)
    reservation = insert(UsageRecord).values(
        organization_id=organization_id, month_start=month_start, review_count=count
    )
    new_count = UsageRecord.review_count + reservation.excluded.review_count
    statement = reservation.on_conflict_do_update(
        index_elements=[UsageRecord.organization_id, UsageRecord.month_start],
        set_={"review_count": new_count},
        where=new_count <= limit,
    ).returning(UsageRecord.review_count)
    total = session.execute(statement).scalar_one_or_none()
    if total is None:
        raise QuotaExceeded("Le lot dépasse le quota mensuel restant.")
    return total
