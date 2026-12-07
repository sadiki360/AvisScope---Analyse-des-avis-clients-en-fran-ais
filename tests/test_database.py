from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, configure_mappers

from app.config import get_database_url
from app.database import Base
from app.models import Review, ReviewTheme, Response
from app.services.organizations import DEFAULT_THEMES, organization_query, seed_default_themes
from app.services.quotas import QuotaExceeded, reserve_monthly_reviews

ROOT = Path(__file__).resolve().parents[1]


def test_maps_all_expected_tables() -> None:
    configure_mappers()
    assert set(Base.metadata.tables) == {
        "users", "organizations", "memberships", "brands", "stores", "products",
        "reviews", "review_imports", "themes", "review_themes", "alerts", "responses", "api_keys",
        "invitations", "usage_records", "alert_rules", "review_alerts",
    }


@pytest.mark.parametrize(
    ("model", "relationship_name", "local_columns"),
    [
        (Review, "brand", {"organization_id", "brand_id"}),
        (Review, "store", {"organization_id", "brand_id", "store_id"}),
        (Review, "product", {"organization_id", "brand_id", "product_id"}),
        (ReviewTheme, "review", {"organization_id", "review_id"}),
        (ReviewTheme, "theme", {"organization_id", "theme_id"}),
        (Response, "review", {"organization_id", "review_id"}),
        (Response, "validator", {"organization_id", "validated_by_user_id"}),
    ],
)
def test_relationships_include_organization(model, relationship_name, local_columns) -> None:
    relationship = getattr(model, relationship_name).property
    assert {column.key for column in relationship.local_columns} == local_columns


def test_review_fingerprint_is_unique_only_within_organization() -> None:
    assert ("organization_id", "fingerprint") in {
        tuple(constraint.columns.keys())
        for constraint in Review.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }


def test_organization_query_compiles_with_scope() -> None:
    compiled = organization_query(Review, 42).compile(dialect=postgresql.dialect())
    assert "WHERE reviews.organization_id =" in str(compiled)
    assert set(compiled.params.values()) == {42}


def test_database_url_uses_psycopg(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/avisscope")
    assert get_database_url().drivername == "postgresql+psycopg"


def test_postgres_connection_timeout_has_a_default_and_obeys_the_url(monkeypatch):
    from app import database

    create_engine = Mock()
    monkeypatch.setattr(database, "create_engine", create_engine)
    for suffix, timeout in (("", 5), ("?connect_timeout=2", None)):
        monkeypatch.setenv("DATABASE_URL", f"postgresql://localhost/avisscope{suffix}")
        # Bypass the cache so this test never replaces a real engine used by other tests.
        database.get_engine.__wrapped__()
        assert create_engine.call_args.kwargs["connect_args"].get("connect_timeout") == timeout


def test_database_url_is_required_only_for_database_access(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        get_database_url()


def test_seed_inserts_four_themes_without_overwriting_existing_rows() -> None:
    session = Mock(spec=Session)
    seed_default_themes(session, 42)
    statement = session.execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert set(statement.params.values()) == {42, *DEFAULT_THEMES}
    assert "ON CONFLICT (organization_id, name) DO NOTHING" in str(statement)


@pytest.mark.parametrize(("plan", "limit"), [("free", 1_000), ("pro", 50_000)])
def test_quota_statement_guards_monthly_increment(plan, limit) -> None:
    session = Mock(spec=Session)
    session.execute.return_value.scalar_one.return_value = plan
    session.execute.return_value.scalar_one_or_none.return_value = limit

    assert reserve_monthly_reviews(session, 42, 2) == limit
    lock, reservation = [
        call.args[0].compile(dialect=postgresql.dialect())
        for call in session.execute.call_args_list
    ]
    assert "FOR NO KEY UPDATE" in str(lock)
    assert "ON CONFLICT (organization_id, month_start) DO UPDATE" in str(reservation)
    assert "WHERE usage_records.review_count + excluded.review_count <=" in str(reservation)
    assert limit in reservation.params.values()
    session.commit.assert_not_called()


def test_quota_rejects_reservation_when_no_row_is_returned() -> None:
    session = Mock(spec=Session)
    session.execute.return_value.scalar_one.return_value = "free"
    session.execute.return_value.scalar_one_or_none.return_value = None
    with pytest.raises(QuotaExceeded):
        reserve_monthly_reviews(session, 42, 2)


def test_initial_migration_renders_upgrade_and_downgrade_offline(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    output = StringIO()
    config = Config(ROOT / "alembic.ini", output_buffer=output)
    command.upgrade(config, "head", sql=True)
    sql = output.getvalue()
    for name in Base.metadata.tables:
        assert f"CREATE TABLE {name} (" in sql
    assert "UNIQUE (organization_id, fingerprint)" in sql
    assert "FOREIGN KEY(organization_id, brand_id, store_id)" in sql
    assert "CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email))" in sql
    assert "USING gin (search_vector)" in sql

    output.seek(0)
    output.truncate()
    command.downgrade(config, "head:base", sql=True)
    for name in Base.metadata.tables:
        assert f"DROP TABLE {name};" in output.getvalue()
