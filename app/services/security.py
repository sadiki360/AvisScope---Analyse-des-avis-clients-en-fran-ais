from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from os import environ
from secrets import token_urlsafe

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type

from app.config import ConfigurationError

SESSION_SECONDS = 3600
ISSUER = "avisscope"
password_hasher = PasswordHasher(type=Type.ID)
# Same Argon2 work for accounts that do not exist.
DUMMY_PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$c2FsdGZvcmludmFsaWR1cw$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"


@dataclass(frozen=True)
class BrowserSession:
    user_id: int
    organization_id: int | None
    csrf: str


def development_mode() -> bool:
    return environ.get("APP_ENV") == "development"


def jwt_secret() -> str:
    value = environ.get("JWT_SECRET", "")
    if len(value.encode()) < 32:
        raise ConfigurationError("JWT_SECRET doit contenir au moins 32 octets.")
    return value


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return password_hasher.verify(encoded, password)
    except (InvalidHashError, VerificationError):
        return False


def issue_session(user_id: int, organization_id: int | None) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id), "org": organization_id, "csrf": token_urlsafe(32),
            "iat": now, "exp": now + timedelta(seconds=SESSION_SECONDS), "iss": ISSUER,
        },
        jwt_secret(),
        algorithm="HS256",
    )


def decode_session(token: str) -> BrowserSession | None:
    try:
        claims = jwt.decode(
            token, jwt_secret(), algorithms=["HS256"], issuer=ISSUER,
            options={"require": ["sub", "org", "csrf", "iat", "exp", "iss"]},
        )
        user_id = int(claims["sub"])
        organization_id = claims["org"]
        csrf = claims["csrf"]
        if user_id > 0 and (
            organization_id is None or (type(organization_id) is int and organization_id > 0)
        ) and isinstance(csrf, str) and len(csrf) == 43:
            return BrowserSession(user_id, organization_id, csrf)
    except (jwt.InvalidTokenError, ValueError):
        pass
    return None


def new_credential() -> str:
    return token_urlsafe(32)


def credential_digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()
