import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.config import get_database_url
from app.database import Base, get_engine, get_session_factory
from app.main import app
from app.models import (
    ApiKey, Brand, Invitation, Membership, Organization, Review, ReviewTheme, Theme,
    UsageRecord, User,
)
from app.services.organizations import DEFAULT_THEMES
from app.services.quotas import QuotaExceeded, reserve_monthly_reviews
from app.services.security import credential_digest

pytestmark = pytest.mark.skipif(
    os.environ.get("AVISSCOPE_RUN_INTEGRATION") != "1",
    reason="Activer les tests sur les services locaux avec AVISSCOPE_RUN_INTEGRATION=1.",
)
ROOT = Path(__file__).resolve().parents[1]
TEST_PASSWORD = "Une phrase de test longue"


@pytest.fixture(scope="module")
def postgres():
    local_url = get_database_url()
    if local_url.host not in {"localhost", "127.0.0.1", "::1"}:
        pytest.fail("Les tests d’intégration exigent un hôte PostgreSQL local.")

    database_name = f"avisscope_test_{uuid4().hex}"
    admin = create_engine(local_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.exec_driver_sql(f'CREATE DATABASE "{database_name}"')
    finally:
        admin.dispose()

    with pytest.MonkeyPatch.context() as settings:
        settings.setenv(
            "DATABASE_URL", local_url.set(database=database_name).render_as_string(hide_password=False)
        )
        settings.setenv("APP_ENV", "development")
        settings.setenv("SMTP_HOST", "")
        settings.setenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000")
        get_engine.cache_clear()
        get_session_factory.cache_clear()
        engine = get_engine()
        config = Config(ROOT / "alembic.ini")
        try:
            with engine.connect() as connection:
                assert connection.scalar(text("select current_database()")) == database_name
            command.upgrade(config, "head")
            expected = {*Base.metadata.tables, "alembic_version"}
            assert set(inspect(engine).get_table_names()) == expected
            command.downgrade(config, "base")
            assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
            command.upgrade(config, "head")
            assert set(inspect(engine).get_table_names()) == expected
            yield get_session_factory()
        finally:
            engine.dispose()
            get_session_factory.cache_clear()
            get_engine.cache_clear()


def csrf(client, path):
    response = client.get(path)
    assert response.status_code == 200
    return re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)


def signup(client, company):
    email = f"{uuid4().hex}@example.com"
    response = client.post("/register", data={
        "csrf": csrf(client, "/register"), "name": "Équipe Test", "email": email,
        "company": company, "password": TEST_PASSWORD,
    })
    assert response.status_code == 303
    return email


def login(client, email):
    response = client.post("/login", data={
        "csrf": csrf(client, "/login"), "email": email, "password": TEST_PASSWORD,
    })
    assert response.status_code == 303


def identity(db, email):
    user = db.scalar(select(User).where(User.email == email))
    membership = db.scalar(select(Membership).where(Membership.user_id == user.id))
    return user.id, membership.organization_id


def invitation(client, email):
    response = client.post("/organization/invitations", data={
        "csrf": csrf(client, "/organization/members"), "email": email, "role": "member",
    })
    assert response.status_code == 200
    assert "Aucun e-mail n’a été envoyé" in response.text
    return re.search(r"#token=([A-Za-z0-9_-]{43})", response.text).group(1)


def test_registration_and_authentication(postgres):
    with TestClient(app, follow_redirects=False) as client:
        email = signup(client, "Atelier inscription")
        assert "Atelier inscription" in client.get("/account").text
        assert client.post("/logout", data={"csrf": csrf(client, "/account")}).status_code == 303
        assert client.get("/account").status_code == 401
        login(client, email)
        assert client.get("/account").status_code == 200
        assert client.post("/register", data={
            "csrf": csrf(client, "/register"), "name": "Autre", "email": email,
            "company": "Organisation qui doit être annulée", "password": TEST_PASSWORD,
        }).status_code == 409

    with postgres() as db:
        user_id, org_id = identity(db, email)
        membership = db.get(Membership, (org_id, user_id))
        assert membership.role == "owner" and membership.organization.plan == "free"
        assert membership.user.password_hash.startswith("$argon2id$")
        themes = db.scalars(select(Theme.name).where(Theme.organization_id == org_id))
        assert set(themes) == set(DEFAULT_THEMES)
        assert db.scalar(select(Organization).where(
            Organization.name == "Organisation qui doit être annulée"
        )) is None


def test_catalog_and_keys_are_isolated_and_revocable(postgres):
    with (
        TestClient(app, follow_redirects=False) as first,
        TestClient(app, follow_redirects=False) as second,
    ):
        email = signup(first, "Première organisation")
        signup(second, "Seconde organisation")
        with postgres() as db:
            _, org_id = identity(db, email)

        assert first.post("/organization/catalog/brands", data={
            "csrf": csrf(first, "/organization"), "name": "Marque privée",
        }).status_code == 303
        assert "Marque privée" in first.get("/organization").text
        assert "Marque privée" not in second.get("/organization").text
        assert second.post("/account/organization", data={
            "csrf": csrf(second, "/account"), "organization_id": org_id,
        }).status_code == 403

        response = first.post("/organization/api-keys", data={
            "csrf": csrf(first, "/organization/api-keys"), "name": "Connecteur privé",
        })
        assert response.status_code == 201
        raw = re.search(r"avs_[A-Za-z0-9_-]{43}", response.text).group()
        headers = {"Authorization": "Bearer " + raw}
        response = first.get("/api/v1/identity", headers=headers)
        assert response.status_code == 200 and response.json()["organization_id"] == org_id
        key_id = response.json()["key_id"]
        with postgres() as db:
            assert db.get(ApiKey, key_id).key_hash == credential_digest(raw)

        path = f"/organization/api-keys/{key_id}/revoke"
        assert second.post(path, data={"csrf": csrf(second, "/organization/api-keys")}).status_code == 404
        assert first.post(path, data={"csrf": csrf(first, "/organization/api-keys")}).status_code == 303
        assert first.get("/api/v1/identity", headers=headers).status_code == 401


def test_invitation_expiration_and_member_permissions(postgres):
    with (
        TestClient(app, follow_redirects=False) as owner,
        TestClient(app, follow_redirects=False) as guest,
    ):
        owner_email = signup(owner, "Équipe hôte")
        guest_email = signup(guest, "Équipe invitée")
        expired_token = invitation(owner, guest_email)
        with postgres.begin() as db:
            _, org_id = identity(db, owner_email)
            expired = db.scalar(select(Invitation).where(
                Invitation.token_hash == credential_digest(expired_token)
            ))
            expired.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        path = "/invitations/accept"
        assert guest.post(path, data={"csrf": csrf(guest, path), "token": expired_token}).status_code == 400
        with postgres() as db:
            guest_id, _ = identity(db, guest_email)
            assert db.get(Membership, (org_id, guest_id)) is None

        token = invitation(owner, guest_email)
        assert guest.post(path, data={"csrf": csrf(guest, path), "token": token}).status_code == 303
        assert "Équipe hôte" in guest.get("/organization").text
        assert guest.get("/organization/api-keys").status_code == 403
        assert guest.post("/organization/catalog/brands", data={
            "csrf": csrf(guest, "/organization"), "name": "Écriture interdite",
        }).status_code == 403
        with postgres() as db:
            assert db.get(Membership, (org_id, guest_id)).role == "member"


def test_only_one_concurrent_acceptance_succeeds(postgres):
    with (
        TestClient(app, follow_redirects=False) as owner,
        TestClient(app, follow_redirects=False) as first,
        TestClient(app, follow_redirects=False) as second,
    ):
        owner_email = signup(owner, "Équipe invitation concurrente")
        guest_email = signup(first, "Invité concurrent")
        login(second, guest_email)
        token = invitation(owner, guest_email)
        path = "/invitations/accept"
        forms = [(client, csrf(client, path)) for client in (first, second)]
        start = Barrier(2)

        def accept(pair):
            client, token_csrf = pair
            start.wait(timeout=10)
            return client.post(path, data={"csrf": token_csrf, "token": token}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(accept, forms)) == [303, 400]

        with postgres() as db:
            _, org_id = identity(db, owner_email)
            guest_id = db.scalar(select(User.id).where(User.email == guest_email))
            count = db.scalar(select(func.count()).select_from(Membership).where(
                Membership.organization_id == org_id, Membership.user_id == guest_id
            ))
            assert count == 1
            assert db.scalar(select(Invitation.status).where(
                Invitation.token_hash == credential_digest(token)
            )) == "accepted"


def review_for(organization_id, fingerprint, **fields):
    return Review(
        organization_id=organization_id, fingerprint=fingerprint, text="Livraison rapide",
        source="test", published_at=datetime.now(UTC), **fields,
    )


def test_postgres_rejects_duplicate_and_cross_organization_references(postgres):
    with postgres.begin() as db:
        first = Organization(name="Contraintes A")
        second = Organization(name="Contraintes B")
        db.add_all([first, second])
        db.flush()
        fingerprint = "1" * 64
        original = review_for(first.id, fingerprint)
        brand = Brand(organization_id=second.id, name="Marque B")
        theme = Theme(organization_id=second.id, name="livraison")
        db.add_all([original, review_for(second.id, fingerprint), brand, theme])
        db.flush()

        cases = [
            (review_for(first.id, fingerprint), "23505"),
            (review_for(first.id, "2" * 64, brand_id=brand.id), "23503"),
            (ReviewTheme(organization_id=first.id, review_id=original.id, theme_id=theme.id), "23503"),
            (review_for(first.id, "3" * 64, sentiment="positive", probability=1.5), "23514"),
        ]
        for row, sqlstate in cases:
            with pytest.raises(IntegrityError) as error:
                with db.begin_nested():
                    db.add(row)
                    db.flush()
            assert error.value.orig.sqlstate == sqlstate


def test_concurrent_quota_and_failed_import_rollback(postgres):
    with postgres.begin() as db:
        organization = Organization(name="Organisation quota", plan="free")
        db.add(organization)
        db.flush()
        organization_id = organization.id

    ready = Barrier(2)

    def reserve(fingerprint):
        try:
            with postgres.begin() as db:
                db.add(review_for(organization_id, fingerprint))
                db.flush()
                ready.wait(timeout=10)
                return reserve_monthly_reviews(db, organization_id, 600)
        except QuotaExceeded:
            return 0

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(reserve, ["a" * 64, "b" * 64])) == [0, 600]

    with pytest.raises(RuntimeError, match="Échec simulé"):
        with postgres.begin() as db:
            db.add(review_for(organization_id, "c" * 64))
            assert reserve_monthly_reviews(db, organization_id, 100) == 700
            db.flush()
            raise RuntimeError("Échec simulé de l’import")

    with postgres() as db:
        assert db.scalar(select(UsageRecord.review_count).where(
            UsageRecord.organization_id == organization_id
        )) == 600
        assert db.scalar(select(func.count()).select_from(Review).where(
            Review.organization_id == organization_id
        )) == 1


def test_redis_connection():
    with Redis.from_url(os.environ["REDIS_URL"], socket_connect_timeout=5) as client:
        assert client.ping()
