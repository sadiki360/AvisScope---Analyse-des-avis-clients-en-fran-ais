from datetime import date, datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Computed, Date, DateTime, Float,
    ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint,
    false, func, text, true,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Identity:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)


class OrganizationOwned:
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )


class CreatedAt:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class User(Identity, CreatedAt, Base):
    __tablename__ = "users"
    __table_args__ = (Index("uq_users_email_lower", func.lower(text("email")), unique=True),)

    name: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str] = mapped_column(Text)


class Organization(Identity, CreatedAt, Base):
    __tablename__ = "organizations"
    __table_args__ = (CheckConstraint("plan IN ('free', 'pro')", name="plan"),)

    name: Mapped[str] = mapped_column(String(150))
    plan: Mapped[str] = mapped_column(String(8), server_default="free")


class Membership(OrganizationOwned, CreatedAt, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'admin', 'member')", name="role"),
        Index("ix_memberships_user_id", "user_id"),
    )

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(8))

    user: Mapped[User] = relationship()
    organization: Mapped[Organization] = relationship()


class Brand(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "brands"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(150))


class Store(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "stores"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "brand_id"], ["brands.organization_id", "brands.id"]
        ),
        UniqueConstraint("organization_id", "brand_id", "id"),
    )

    brand_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(150))
    brand: Mapped[Brand] = relationship(viewonly=True)


class Product(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "products"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "brand_id"], ["brands.organization_id", "brands.id"]
        ),
        UniqueConstraint("organization_id", "brand_id", "id"),
    )

    brand_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(150))
    brand: Mapped[Brand] = relationship(viewonly=True)


class Review(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "fingerprint"),
        ForeignKeyConstraint(
            ["organization_id", "brand_id"], ["brands.organization_id", "brands.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "brand_id", "store_id"],
            ["stores.organization_id", "stores.brand_id", "stores.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "brand_id", "product_id"],
            ["products.organization_id", "products.brand_id", "products.id"],
        ),
        CheckConstraint(
            "brand_id IS NOT NULL OR (store_id IS NULL AND product_id IS NULL)",
            name="brand_required",
        ),
        CheckConstraint("sentiment IN ('positive', 'negative')", name="sentiment"),
        CheckConstraint("probability BETWEEN 0 AND 1", name="probability"),
        CheckConstraint(
            "(sentiment IS NULL) = (probability IS NULL)", name="sentiment_probability"
        ),
        CheckConstraint("status IN ('pending', 'processing', 'completed', 'failed')", name="status"),
        CheckConstraint("analysis_attempts >= 0", name="analysis_attempts"),
        Index("ix_reviews_org_published", "organization_id", "published_at"),
        Index("ix_reviews_org_brand_published", "organization_id", "brand_id", "published_at"),
        Index("ix_reviews_org_store_published", "organization_id", "store_id", "published_at"),
        Index("ix_reviews_org_product_published", "organization_id", "product_id", "published_at"),
        Index("ix_reviews_org_status", "organization_id", "status"),
        Index("ix_reviews_org_analyzed", "organization_id", "analyzed_at"),
        Index("ix_reviews_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_reviews_analysis_due", "analysis_next_at", "id",
            postgresql_where=text("status IN ('pending', 'processing')"),
        ),
    )

    brand_id: Mapped[int | None] = mapped_column(BigInteger)
    store_id: Mapped[int | None] = mapped_column(BigInteger)
    product_id: Mapped[int | None] = mapped_column(BigInteger)
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(80))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fingerprint: Mapped[str] = mapped_column(String(64))
    sentiment: Mapped[str | None] = mapped_column(String(8))
    probability: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(12), server_default="pending")
    external_id: Mapped[str | None] = mapped_column(String(200))
    analysis_attempts: Mapped[int] = mapped_column(server_default="0")
    analysis_next_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    analysis_error: Mapped[str | None] = mapped_column(String(80))
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sentiment_model_version: Mapped[str | None] = mapped_column(String(160))
    themes_model_version: Mapped[str | None] = mapped_column(String(160))
    analysis_epoch: Mapped[int] = mapped_column(server_default="0")
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('french'::regconfig, text)", persisted=True)
    )

    brand: Mapped[Brand | None] = relationship(viewonly=True)
    store: Mapped[Store | None] = relationship(viewonly=True)
    product: Mapped[Product | None] = relationship(viewonly=True)


class ReviewImport(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "review_imports"
    __table_args__ = (
        CheckConstraint("source IN ('csv', 'api')", name="source"),
        CheckConstraint("imported >= 0 AND rejected >= 0 AND duplicates >= 0", name="counts"),
        Index("ix_review_imports_org_id", "organization_id", "id"),
    )

    source: Mapped[str] = mapped_column(String(3))
    imported: Mapped[int]
    rejected: Mapped[int]
    duplicates: Mapped[int]


class Theme(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "themes"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(100))


class ReviewTheme(OrganizationOwned, Base):
    __tablename__ = "review_themes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "review_id"], ["reviews.organization_id", "reviews.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "theme_id"], ["themes.organization_id", "themes.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("score BETWEEN 0 AND 1", name="score"),
        Index("ix_review_themes_org_theme", "organization_id", "theme_id"),
    )

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    review_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    theme_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    score: Mapped[float | None] = mapped_column(Float)

    review: Mapped[Review] = relationship(viewonly=True)
    theme: Mapped[Theme] = relationship(viewonly=True)


class Alert(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint("period_end > period_start", name="period"),
        CheckConstraint("observed_rate BETWEEN 0 AND 1", name="observed_rate"),
        CheckConstraint("baseline_rate BETWEEN 0 AND 1", name="baseline_rate"),
        CheckConstraint("volume > 0", name="volume"),
        CheckConstraint("p_value BETWEEN 0 AND 1", name="p_value"),
        CheckConstraint("status IN ('open', 'acknowledged', 'closed')", name="status"),
        Index("ix_alerts_org_period", "organization_id", "period_end"),
    )

    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_rate: Mapped[float] = mapped_column(Float)
    baseline_rate: Mapped[float] = mapped_column(Float)
    volume: Mapped[int]
    p_value: Mapped[float]
    significant: Mapped[bool] = mapped_column(Boolean, server_default=false())
    status: Mapped[str] = mapped_column(String(16), server_default="open")


class Response(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "responses"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "review_id"], ["reviews.organization_id", "reviews.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "validated_by_user_id"],
            ["memberships.organization_id", "memberships.user_id"],
        ),
        CheckConstraint("status IN ('draft', 'validated', 'sent')", name="status"),
        CheckConstraint(
            "(validated_by_user_id IS NULL) = (validated_at IS NULL) "
            "AND (status = 'draft' OR validated_at IS NOT NULL) "
            "AND (status = 'sent') = (sent_at IS NOT NULL)",
            name="validation_dates",
        ),
        Index("ix_responses_org_review", "organization_id", "review_id"),
        Index("ix_responses_org_validator", "organization_id", "validated_by_user_id"),
    )

    review_id: Mapped[int] = mapped_column(BigInteger)
    proposed_text: Mapped[str] = mapped_column(Text)
    edited_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), server_default="draft")
    validated_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    review: Mapped[Review] = relationship(viewonly=True)
    validator: Mapped[Membership | None] = relationship(viewonly=True)


class AlertRule(OrganizationOwned, Base):
    __tablename__ = "alert_rules"
    __table_args__ = (
        CheckConstraint("threshold BETWEEN 0 AND 1", name="threshold"),
        CheckConstraint("minimum_volume >= 10", name="minimum_volume"),
        ForeignKeyConstraint(
            ["organization_id", "theme_id"], ["themes.organization_id", "themes.id"],
            ondelete="CASCADE",
        ),
    )

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=true())
    threshold: Mapped[float] = mapped_column(Float, server_default="0.75")
    theme_id: Mapped[int | None] = mapped_column(BigInteger)
    spikes_enabled: Mapped[bool] = mapped_column(Boolean, server_default=true())
    minimum_volume: Mapped[int] = mapped_column(server_default="20")


class ReviewAlert(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "review_alerts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "review_id"], ["reviews.organization_id", "reviews.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("organization_id", "review_id"),
        CheckConstraint("status IN ('open', 'acknowledged', 'closed')", name="status"),
        CheckConstraint("priority IN ('normal', 'high')", name="priority"),
        Index("ix_review_alerts_org_status", "organization_id", "status"),
    )

    review_id: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(200))
    priority: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), server_default="open")

    review: Mapped[Review] = relationship(viewonly=True)


class ApiKey(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'revoked')", name="status"),
        CheckConstraint("key_hash ~ '^[0-9a-f]{64}$'", name="key_hash_format"),
        Index("ix_api_keys_org_status", "organization_id", "status"),
    )

    name: Mapped[str] = mapped_column(String(150))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(8), server_default="active")
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invitation(Identity, OrganizationOwned, CreatedAt, Base):
    __tablename__ = "invitations"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'member')", name="role"),
        CheckConstraint("status IN ('pending', 'accepted', 'revoked', 'expired')", name="status"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_format"),
        Index("ix_invitations_org_email", "organization_id", "email"),
    )

    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[str] = mapped_column(String(8))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(8), server_default="pending")


class UsageRecord(OrganizationOwned, Base):
    __tablename__ = "usage_records"
    __table_args__ = (
        CheckConstraint("EXTRACT(DAY FROM month_start) = 1", name="month_start"),
        CheckConstraint("review_count BETWEEN 0 AND 50000", name="review_count"),
    )

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    month_start: Mapped[date] = mapped_column(Date, primary_key=True)
    review_count: Mapped[int] = mapped_column(server_default="0")
