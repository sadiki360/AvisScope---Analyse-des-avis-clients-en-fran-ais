from typing import TypeVar

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import OrganizationOwned, Theme

DEFAULT_THEMES = ("livraison", "prix", "qualité", "service")
OwnedModel = TypeVar("OwnedModel", bound=OrganizationOwned)


def organization_query(model: type[OwnedModel], organization_id: int) -> Select[tuple[OwnedModel]]:
    return select(model).where(model.organization_id == organization_id)


def seed_default_themes(session: Session, organization_id: int) -> None:
    """À appeler dans la transaction de création de l’organisation."""
    statement = insert(Theme).values(
        [{"organization_id": organization_id, "name": name} for name in DEFAULT_THEMES]
    )
    session.execute(statement.on_conflict_do_nothing(index_elements=[Theme.organization_id, Theme.name]))
