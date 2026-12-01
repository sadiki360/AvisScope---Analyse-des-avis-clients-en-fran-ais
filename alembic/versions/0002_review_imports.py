"""Importations d’avis et reprise des analyses."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "review_imports",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("organization_id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.String(3), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("imported", sa.Integer(), nullable=False),
        sa.Column("rejected", sa.Integer(), nullable=False),
        sa.Column("duplicates", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name=op.f("fk_review_imports_organization_id_organizations"), ondelete="CASCADE",
        ),
        sa.CheckConstraint("source IN ('csv', 'api')", name=op.f("ck_review_imports_source")),
        sa.CheckConstraint(
            "imported >= 0 AND rejected >= 0 AND duplicates >= 0",
            name=op.f("ck_review_imports_counts"),
        ),
    )
    op.create_index("ix_review_imports_org_id", "review_imports", ["organization_id", "id"])
    op.add_column("reviews", sa.Column("external_id", sa.String(200), nullable=True))
    op.add_column("reviews", sa.Column("analysis_attempts", sa.Integer(), server_default="0", nullable=False))
    op.add_column("reviews", sa.Column("analysis_next_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.add_column("reviews", sa.Column("analysis_error", sa.String(80), nullable=True))
    op.create_check_constraint(op.f("ck_reviews_analysis_attempts"), "reviews", "analysis_attempts >= 0")
    op.drop_constraint(op.f("ck_reviews_status"), "reviews", type_="check")
    op.execute("UPDATE reviews SET status = 'completed' WHERE status = 'processed'")
    op.create_check_constraint(
        op.f("ck_reviews_status"), "reviews", "status IN ('pending', 'processing', 'completed', 'failed')"
    )
    op.create_index(
        "ix_reviews_analysis_due", "reviews", ["analysis_next_at", "id"],
        postgresql_where=sa.text("status IN ('pending', 'processing')"),
    )


def downgrade() -> None:
    op.drop_index("ix_reviews_analysis_due", table_name="reviews")
    op.drop_constraint(op.f("ck_reviews_status"), "reviews", type_="check")
    op.execute("UPDATE reviews SET status = 'processed' WHERE status = 'completed'")
    op.create_check_constraint(
        op.f("ck_reviews_status"), "reviews", "status IN ('pending', 'processing', 'processed', 'failed')"
    )
    op.drop_constraint(op.f("ck_reviews_analysis_attempts"), "reviews", type_="check")
    op.drop_column("reviews", "analysis_error")
    op.drop_column("reviews", "analysis_next_at")
    op.drop_column("reviews", "analysis_attempts")
    op.drop_column("reviews", "external_id")
    op.drop_table("review_imports")
