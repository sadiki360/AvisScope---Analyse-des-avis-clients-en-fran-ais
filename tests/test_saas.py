import re
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.main import app
from app.models import ApiKey, Brand, Invitation, Membership, Organization, User
from app.services.integrations import accept_invitation, create_invitation
from app.services.mail import InvitationMailer
from app.services.plans import PLANS, require_feature
from app.services.security import (
    ISSUER, credential_digest, decode_session, hash_password, issue_session, verify_password,
)

TEST_SECRET = "unit-test-only-" * 4
RAW_TOKEN = "x" * 43


@pytest.fixture(autouse=True)
def configuration(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("JWT_SECRET", TEST_SECRET)


@pytest.fixture
def db():
    session = Mock(spec=Session)
    session.scalars.return_value = []
    app.dependency_overrides[get_db] = lambda: session
    try:
        yield session
    finally:
        del app.dependency_overrides[get_db]


@pytest.fixture
def browser():
    with TestClient(app, follow_redirects=False) as client:
        yield client


@pytest.fixture
def user():
    return User(id=10, name="Nadia", email="nadia@example.com")


def login_cookie(browser, user, org_id=20):
    token = issue_session(user.id, org_id)
    browser.cookies.set("avisscope_session", token, domain="testserver.local")
    return decode_session(token).csrf


def actor(db, user, role="owner", plan="free"):
    organization = Organization(id=20, name="Atelier", plan=plan)
    membership = Membership(user_id=user.id, organization_id=20, role=role, organization=organization)
    db.get.return_value = user
    db.scalar.side_effect = [membership, organization, membership]
    return membership


def form_csrf(response):
    return re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)


def test_password_hash_is_argon2id_with_unique_salt():
    plain = "a test passphrase"
    encoded = hash_password(plain)
    assert encoded.startswith("$argon2id$")
    assert hash_password(plain) != encoded
    assert verify_password(plain, encoded)
    assert not verify_password("incorrect", encoded)
    assert not verify_password(plain, "invalid hash")


def test_jwt_validation_tampering_and_expiration():
    token = issue_session(10, 20)
    session = decode_session(token)
    assert (session.user_id, session.organization_id) == (10, 20)
    assert decode_session(token.rsplit(".", 1)[0] + "." + "A" * 43) is None
    now = datetime.now(UTC)
    expired = jwt.encode(
        {"iss": ISSUER, "sub": "10", "org": 20, "csrf": RAW_TOKEN,
         "iat": now - timedelta(hours=2), "exp": now - timedelta(hours=1)},
        TEST_SECRET, algorithm="HS256",
    )
    assert decode_session(expired) is None


@pytest.mark.parametrize("path", [
    "/account", "/organization", "/organization/members", "/organization/api-keys",
    "/organization/plan", "/invitations/accept", "/api/v1/identity",
])
def test_private_routes_reject_anonymous_without_database(browser, path):
    assert browser.get(path).status_code == 401


def test_production_csrf_cookie_has_secure_host_prefix(browser, monkeypatch):
    monkeypatch.delenv("APP_ENV")
    header = browser.get("/login").headers["set-cookie"].lower()
    assert header.startswith("__host-avisscope_csrf=")
    assert "secure" in header and "httponly" in header and "samesite=lax" in header


def test_csrf_rejects_missing_and_wrong_token(browser, db, user):
    for data in ({}, {"csrf": "incorrect"}):
        assert browser.post("/login", data=data).status_code == 403
    login_cookie(browser, user)
    assert browser.post("/logout").status_code == 403
    db.get.assert_not_called()
    db.scalar.assert_not_called()


def test_registration_creates_free_owner_and_themes_in_one_commit(browser, db):
    values = {"name": " Nadia ", "email": "NADIA@example.com",
              "password": "a long test password", "company": "Atelier"}

    def primary_keys():
        membership = db.add.call_args.args[0]
        membership.user_id, membership.organization_id = 10, 20

    db.flush.side_effect = primary_keys
    response = browser.post("/register", data={**values, "csrf": form_csrf(browser.get("/register"))})
    assert response.status_code == 303
    membership = db.add.call_args.args[0]
    assert (membership.role, membership.organization.plan) == ("owner", "free")
    assert (membership.user.name, membership.user.email) == ("Nadia", "nadia@example.com")
    assert verify_password(values["password"], membership.user.password_hash)
    assert "INSERT INTO themes" in str(db.execute.call_args.args[0])
    db.commit.assert_called_once()
    assert decode_session(browser.cookies["avisscope_session"]).organization_id == 20


def test_registration_rolls_back_on_unique_constraint(browser, db):
    db.flush.side_effect = IntegrityError("insert", {}, Exception("duplicate"))
    response = browser.post("/register", data={
        "name": "Nadia", "email": "nadia@example.com", "password": "long test password",
        "company": "Atelier", "csrf": form_csrf(browser.get("/register")),
    })
    assert response.status_code == 409
    db.rollback.assert_called_once()
    db.commit.assert_not_called()
    assert "avisscope_session" not in browser.cookies


def test_login_and_logout(browser, db, user):
    user.password_hash = hash_password("a test passphrase")
    db.scalar.return_value = user
    db.scalars.return_value = [Membership(organization_id=20, user_id=10, role="owner")]
    response = browser.post("/login", data={
        "email": user.email, "password": "a test passphrase",
        "csrf": form_csrf(browser.get("/login")),
    })
    assert response.status_code == 303
    session = decode_session(browser.cookies["avisscope_session"])
    assert session.organization_id == 20
    assert browser.post("/logout", data={"csrf": session.csrf}).status_code == 303
    assert browser.get("/account").status_code == 401


def test_login_rejects_wrong_password(browser, db, user):
    user.password_hash = hash_password("a valid test passphrase")
    db.scalar.return_value = user
    response = browser.post("/login", data={
        "email": user.email, "password": "incorrect", "csrf": form_csrf(browser.get("/login")),
    })
    assert response.status_code == 401
    assert "avisscope_session" not in browser.cookies


def test_active_organization_must_be_authorized(browser, db, user):
    csrf = login_cookie(browser, user)
    db.get.return_value = user
    db.scalar.return_value = None
    response = browser.post("/account/organization", data={"csrf": csrf, "organization_id": 99})
    assert response.status_code == 403
    lookup = db.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert set(lookup.params.values()) == {99, 10}
    assert decode_session(browser.cookies["avisscope_session"]).organization_id == 20
    assert browser.get("/organization").status_code == 403
    assert browser.get("/account").status_code == 200


def test_switches_organization_only_after_membership_check(browser, db, user):
    csrf = login_cookie(browser, user)
    db.get.return_value = user
    db.scalar.return_value = Membership(organization_id=30, user_id=10, role="member")
    response = browser.post("/account/organization", data={"csrf": csrf, "organization_id": 30})
    assert response.status_code == 303
    assert decode_session(browser.cookies["avisscope_session"]).organization_id == 30


def test_private_pages_render_current_organization(browser, db, user):
    login_cookie(browser, user)
    membership = actor(db, user)
    db.scalar.side_effect = None
    db.scalar.return_value = membership
    db.scalars.return_value = [membership]
    assert "Atelier" in browser.get("/account").text
    db.scalars.return_value = []
    db.execute.return_value.all.return_value = [(membership, user.name, user.email)]
    assert "Atelier" in browser.get("/organization").text
    assert user.email in browser.get("/organization/members").text
    assert "Plan Gratuit" in browser.get("/organization/plan").text


def test_member_cannot_create_keys(browser, db, user):
    csrf = login_cookie(browser, user)
    actor(db, user, "member")
    response = browser.post("/organization/api-keys", data={"csrf": csrf, "name": "Test"})
    assert response.status_code == 403
    db.add.assert_not_called()


def test_admin_cannot_grant_admin_role(browser, db, user):
    csrf = login_cookie(browser, user)
    actor(db, user, "admin")
    response = browser.post("/organization/members/12/role", data={"csrf": csrf, "role": "admin"})
    assert response.status_code == 403
    db.commit.assert_not_called()


def test_brand_id_from_another_organization_cannot_be_used(browser, db, user):
    csrf = login_cookie(browser, user)
    membership = actor(db, user)
    db.scalar.side_effect = [membership, membership.organization, membership, None]
    response = browser.post("/organization/catalog/stores", data={
        "csrf": csrf, "name": "Boutique", "brand_id": 99, "organization_id": 99,
    })
    assert response.status_code == 404
    lookup = db.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert set(lookup.params.values()) == {99, 20}
    db.add.assert_not_called()


def test_invitation_is_hashed_expires_and_can_be_used_once(db, user):
    raw = create_invitation(db, 20, user.email, "member")
    invitation = db.add.call_args.args[0]
    assert invitation.token_hash == credential_digest(raw) != raw
    assert timedelta(hours=47) < invitation.expires_at - datetime.now(UTC) <= timedelta(hours=48)
    invitation.status = "pending"
    db.scalar.return_value = invitation
    assert accept_invitation(db, raw, user) == 20
    assert invitation.status == "accepted"
    with pytest.raises(HTTPException) as denied:
        accept_invitation(db, raw, user)
    assert denied.value.status_code == 400
    db.execute.assert_called_once()


@pytest.mark.parametrize("reason", ["expired", "another address"])
def test_invalid_invitation_cannot_create_membership(db, user, reason):
    expires = datetime.now(UTC) + timedelta(hours=1 if reason == "another address" else -1)
    email = "another@example.com" if reason == "another address" else user.email
    db.scalar.return_value = Invitation(email=email, status="pending", expires_at=expires)
    with pytest.raises(HTTPException):
        accept_invitation(db, RAW_TOKEN, user)
    db.execute.assert_not_called()


def test_dev_invitation_indicates_no_mail(browser, db, user, monkeypatch):
    for name in ("SMTP_HOST", "PUBLIC_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    csrf = login_cookie(browser, user)
    actor(db, user)
    response = browser.post("/organization/invitations", data={
        "csrf": csrf, "email": "colleague@example.com", "role": "member",
    })
    assert response.status_code == 200
    assert "Aucun e-mail n’a été envoyé" in response.text
    assert "/invitations/accept#token=" in response.text
    db.commit.assert_called_once()


def test_acceptance_selects_invited_organization(browser, db, user):
    csrf = login_cookie(browser, user)
    db.get.return_value = user
    invitation = Invitation(
        email=user.email, status="pending", expires_at=datetime.now(UTC) + timedelta(hours=1),
        organization_id=30, role="member",
    )
    db.scalar.return_value = invitation
    response = browser.post("/invitations/accept", data={"csrf": csrf, "token": RAW_TOKEN})
    assert response.status_code == 303 and invitation.status == "accepted"
    assert decode_session(browser.cookies["avisscope_session"]).organization_id == 30
    db.commit.assert_called_once()


def test_production_mail_requires_smtp(monkeypatch):
    monkeypatch.delenv("APP_ENV")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://avisscope.example.com")
    with pytest.raises(ValueError, match="SMTP_HOST"):
        InvitationMailer.from_environment()


def test_key_is_displayed_once_and_used_as_bearer(browser, db, user):
    csrf = login_cookie(browser, user)
    membership = actor(db, user)
    response = browser.post("/organization/api-keys", data={"csrf": csrf, "name": "Équipe"})
    assert response.status_code == 201 and response.headers["cache-control"] == "no-store"
    raw = re.search(r"avs_[A-Za-z0-9_-]{43}", response.text).group()
    key = db.add.call_args.args[0]
    assert isinstance(key, ApiKey) and key.key_hash == credential_digest(raw)
    key.id, key.status = 12, "active"
    db.scalar.side_effect = None
    db.scalar.return_value = key
    response = browser.get("/api/v1/identity", headers={"Authorization": f"Bearer {raw}"})
    assert response.json() == {"organization_id": 20, "key_id": 12}
    assert key.last_used_at is not None
    db.scalar.return_value = membership
    db.scalars.return_value = [key]
    response = browser.get("/organization/api-keys")
    assert response.status_code == 200 and raw not in response.text and key.key_hash not in response.text


def test_revocation_is_scoped_and_revoked_key_is_denied(browser, db, user):
    csrf = login_cookie(browser, user)
    membership = actor(db, user)
    key = ApiKey(id=12, organization_id=20, status="active")
    db.scalar.side_effect = [membership, membership.organization, membership, key]
    response = browser.post("/organization/api-keys/12/revoke", data={"csrf": csrf})
    assert response.status_code == 303 and key.status == "revoked" and key.revoked_at is not None
    assert set(db.scalar.call_args.args[0].compile().params.values()) == {20, 12}
    db.scalar.side_effect = None
    db.scalar.return_value = None
    response = browser.get("/api/v1/identity", headers={"Authorization": "Bearer avs_" + RAW_TOKEN})
    assert response.status_code == 401
    assert "active" in db.scalar.call_args.args[0].compile().params.values()


@pytest.mark.parametrize(("plan", "expected"), [("free", 403), ("pro", 303)])
def test_plan_controls_second_brand(browser, db, user, plan, expected):
    csrf = login_cookie(browser, user)
    membership = actor(db, user, plan=plan)
    db.scalar.side_effect = [membership, membership.organization, membership, Brand(id=2)]
    response = browser.post("/organization/catalog/brands", data={"csrf": csrf, "name": "Seconde"})
    assert response.status_code == expected
    assert db.add.called == (plan == "pro")


def test_plans_have_expected_caps_and_features(browser):
    assert PLANS["free"].monthly_reviews == 1000
    assert PLANS["pro"].monthly_reviews == 50000
    require_feature("free", "sentiment")
    for feature in ("themes", "alerts", "responses", "multiple_brands"):
        require_feature("pro", feature)
        with pytest.raises(HTTPException):
            require_feature("free", feature)
    assert browser.post("/organization/plan", data={"plan": "pro"}).status_code == 405
