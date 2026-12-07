"""Analyse des avis et alertes individuelles."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("reviews", sa.Column("analyzed_at", sa.DateTime(timezone=True)))
    op.add_column("reviews", sa.Column("sentiment_model_version", sa.String(160)))
    op.add_column("reviews", sa.Column("themes_model_version", sa.String(160)))
    op.add_column("reviews", sa.Column("analysis_epoch", sa.Integer(), nullable=False, server_default="0"))
    op.create_index("ix_reviews_org_analyzed", "reviews", ["organization_id", "analyzed_at"])
    op.create_table(
        "alert_rules",
        sa.Column("organization_id", sa.BigInteger(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("threshold", sa.Float(), nullable=False, server_default="0.75"),
        sa.Column("theme_id", sa.BigInteger()),
        sa.Column("spikes_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("minimum_volume", sa.Integer(), nullable=False, server_default="20"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["organization_id", "theme_id"], ["themes.organization_id", "themes.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("threshold BETWEEN 0 AND 1", name="threshold"),
        sa.CheckConstraint("minimum_volume >= 10", name="minimum_volume"),
    )
    op.create_table(
        "review_alerts",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("organization_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("review_id", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("priority", sa.String(8), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["organization_id", "review_id"], ["reviews.organization_id", "reviews.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("organization_id", "review_id"),
        sa.CheckConstraint("status IN ('open', 'acknowledged', 'closed')", name="status"),
        sa.CheckConstraint("priority IN ('normal', 'high')", name="priority"),
    )
    op.create_index("ix_review_alerts_org_status", "review_alerts", ["organization_id", "status"])


def downgrade():
    op.drop_table("review_alerts")
    op.drop_table("alert_rules")
    op.drop_index("ix_reviews_org_analyzed", table_name="reviews")
    for name in ("analysis_epoch", "themes_model_version", "sentiment_model_version", "analyzed_at"):
        op.drop_column("reviews", name)
