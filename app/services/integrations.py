from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import ApiKey, Invitation, Membership, User
from app.services.organizations import organization_query
from app.services.security import credential_digest, new_credential


def create_invitation(db: Session, organization_id: int, email: str, role: str) -> str:
    token = new_credential()
    db.add(Invitation(
        organization_id=organization_id, email=email, role=role,
        token_hash=credential_digest(token), expires_at=datetime.now(UTC) + timedelta(hours=48),
    ))
    return token


def accept_invitation(db: Session, token: str, user: User) -> int:
    invitation = db.scalar(
        select(Invitation).where(Invitation.token_hash == credential_digest(token)).with_for_update()
    )
    if (
        invitation is None or invitation.status != "pending"
        or invitation.expires_at <= datetime.now(UTC) or invitation.email.lower() != user.email.lower()
    ):
        raise HTTPException(400, "Invitation invalide, expirée ou liée à une autre adresse e-mail.")

    membership = insert(Membership).values(
        organization_id=invitation.organization_id, user_id=user.id, role=invitation.role
    )
    db.execute(membership.on_conflict_do_nothing(
        index_elements=[Membership.organization_id, Membership.user_id]
    ))
    invitation.status = "accepted"
    return invitation.organization_id


def create_api_key(db: Session, organization_id: int, name: str) -> str:
    key = "avs_" + new_credential()
    db.add(ApiKey(organization_id=organization_id, name=name, key_hash=credential_digest(key)))
    return key


def revoke_api_key(db: Session, organization_id: int, key_id: int) -> None:
    key = db.scalar(
        organization_query(ApiKey, organization_id).where(ApiKey.id == key_id).with_for_update()
    )
    if key is None:
        raise HTTPException(404, "Clé API introuvable.")
    if key.status == "active":
        key.status = "revoked"
        key.revoked_at = datetime.now(UTC)


def authenticate_api_key(db: Session, value: str) -> ApiKey:
    if not value.startswith("avs_") or len(value) != 47:
        raise HTTPException(401, "Clé API invalide.", headers={"WWW-Authenticate": "Bearer"})
    key = db.scalar(
        select(ApiKey).where(ApiKey.key_hash == credential_digest(value), ApiKey.status == "active")
        .with_for_update()
    )
    if key is None:
        raise HTTPException(401, "Clé API invalide.", headers={"WWW-Authenticate": "Bearer"})
    key.last_used_at = datetime.now(UTC)
    return key
