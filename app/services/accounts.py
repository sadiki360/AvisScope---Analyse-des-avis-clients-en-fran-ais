from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Membership, Organization, User
from app.services.organizations import seed_default_themes
from app.services.security import DUMMY_PASSWORD_HASH, hash_password, verify_password


def register_account(db: Session, name: str, email: str, password: str, company: str) -> Membership:
    user = User(name=name, email=email, password_hash=hash_password(password))
    organization = Organization(name=company, plan="free")
    membership = Membership(user=user, organization=organization, role="owner")
    db.add(membership)
    db.flush()
    seed_default_themes(db, membership.organization_id)
    return membership


def authenticate_account(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if not verify_password(password, user.password_hash if user else DUMMY_PASSWORD_HASH) or user is None:
        raise HTTPException(401, "Adresse e-mail ou mot de passe incorrect.")
    return user
