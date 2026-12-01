from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Membership, Organization
from app.services.organizations import organization_query

MANAGERS = frozenset({"owner", "admin"})
ROLE_LABELS = {"owner": "Propriétaire", "admin": "Administrateur", "member": "Membre"}


def membership_for(db: Session, user_id: int, organization_id: int) -> Membership:
    query = (
        organization_query(Membership, organization_id).where(Membership.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    membership = db.scalar(query)
    if membership is None:
        raise HTTPException(403, "Vous n’avez pas accès à cette organisation.")
    return membership


def user_memberships(db: Session, user_id: int) -> list[Membership]:
    return list(db.scalars(
        select(Membership).where(Membership.user_id == user_id)
        .options(joinedload(Membership.organization)).order_by(Membership.organization_id)
    ))


def require_role(membership: Membership, roles: frozenset[str]) -> None:
    if membership.role not in roles:
        raise HTTPException(403, "Vous n’avez pas la permission d’effectuer cette action.")


def lock_organization(db: Session, organization_id: int) -> Organization:
    organization = db.scalar(
        select(Organization).where(Organization.id == organization_id)
        .with_for_update(key_share=True).execution_options(populate_existing=True)
    )
    if organization is None:
        raise HTTPException(404, "Organisation introuvable.")
    return organization
