"""Initial PostgreSQL schema."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'organizations',
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('plan', sa.String(length=8), server_default='free', nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("plan IN ('free', 'pro')", name=op.f('ck_organizations_plan')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_organizations')),
    )
    op.create_table(
        'users',
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('password_hash', sa.Text(), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    )
    op.create_index('uq_users_email_lower', 'users', [sa.literal_column('lower(email)')], unique=True)
    op.create_table(
        'alerts',
        sa.Column('period_start', sa.DateTime(timezone=True), nullable=False),
        sa.Column('period_end', sa.DateTime(timezone=True), nullable=False),
        sa.Column('observed_rate', sa.Float(), nullable=False),
        sa.Column('baseline_rate', sa.Float(), nullable=False),
        sa.Column('volume', sa.Integer(), nullable=False),
        sa.Column('p_value', sa.Float(), nullable=False),
        sa.Column('significant', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('status', sa.String(length=16), server_default='open', nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("status IN ('open', 'acknowledged', 'closed')", name=op.f('ck_alerts_status')),
        sa.CheckConstraint('baseline_rate BETWEEN 0 AND 1', name=op.f('ck_alerts_baseline_rate')),
        sa.CheckConstraint('observed_rate BETWEEN 0 AND 1', name=op.f('ck_alerts_observed_rate')),
        sa.CheckConstraint('p_value BETWEEN 0 AND 1', name=op.f('ck_alerts_p_value')),
        sa.CheckConstraint('period_end > period_start', name=op.f('ck_alerts_period')),
        sa.CheckConstraint('volume > 0', name=op.f('ck_alerts_volume')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_alerts_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_alerts')),
    )
    op.create_index('ix_alerts_org_period', 'alerts', ['organization_id', 'period_end'], unique=False)
    op.create_table(
        'api_keys',
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('key_hash', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=8), server_default='active', nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("key_hash ~ '^[0-9a-f]{64}$'", name=op.f('ck_api_keys_key_hash_format')),
        sa.CheckConstraint("status IN ('active', 'revoked')", name=op.f('ck_api_keys_status')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_api_keys_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_api_keys')),
        sa.UniqueConstraint('key_hash', name=op.f('uq_api_keys_key_hash')),
    )
    op.create_index('ix_api_keys_org_status', 'api_keys', ['organization_id', 'status'], unique=False)
    op.create_table(
        'brands',
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_brands_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_brands')),
        sa.UniqueConstraint('organization_id', 'id', name=op.f('uq_brands_organization_id_id')),
        sa.UniqueConstraint('organization_id', 'name', name=op.f('uq_brands_organization_id_name')),
    )
    op.create_table(
        'invitations',
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('role', sa.String(length=8), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(length=8), server_default='pending', nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("role IN ('admin', 'member')", name=op.f('ck_invitations_role')),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'revoked', 'expired')", name=op.f('ck_invitations_status')),
        sa.CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name=op.f('ck_invitations_token_hash_format')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_invitations_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_invitations')),
        sa.UniqueConstraint('token_hash', name=op.f('uq_invitations_token_hash')),
    )
    op.create_index('ix_invitations_org_email', 'invitations', ['organization_id', 'email'], unique=False)
    op.create_table(
        'memberships',
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('role', sa.String(length=8), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'admin', 'member')", name=op.f('ck_memberships_role')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_memberships_organization_id_organizations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_memberships_user_id_users'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('organization_id', 'user_id', name=op.f('pk_memberships')),
    )
    op.create_index('ix_memberships_user_id', 'memberships', ['user_id'], unique=False)
    op.create_table(
        'themes',
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_themes_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_themes')),
        sa.UniqueConstraint('organization_id', 'id', name=op.f('uq_themes_organization_id_id')),
        sa.UniqueConstraint('organization_id', 'name', name=op.f('uq_themes_organization_id_name')),
    )
    op.create_table(
        'usage_records',
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('month_start', sa.Date(), nullable=False),
        sa.Column('review_count', sa.Integer(), server_default='0', nullable=False),
        sa.CheckConstraint('EXTRACT(DAY FROM month_start) = 1', name=op.f('ck_usage_records_month_start')),
        sa.CheckConstraint('review_count BETWEEN 0 AND 50000', name=op.f('ck_usage_records_review_count')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_usage_records_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('organization_id', 'month_start', name=op.f('pk_usage_records')),
    )
    op.create_table(
        'products',
        sa.Column('brand_id', sa.BigInteger(), nullable=False),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['organization_id', 'brand_id'], ['brands.organization_id', 'brands.id'], name=op.f('fk_products_organization_id_brand_id_brands')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_products_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_products')),
        sa.UniqueConstraint('organization_id', 'brand_id', 'id', name=op.f('uq_products_organization_id_brand_id_id')),
    )
    op.create_table(
        'stores',
        sa.Column('brand_id', sa.BigInteger(), nullable=False),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['organization_id', 'brand_id'], ['brands.organization_id', 'brands.id'], name=op.f('fk_stores_organization_id_brand_id_brands')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_stores_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_stores')),
        sa.UniqueConstraint('organization_id', 'brand_id', 'id', name=op.f('uq_stores_organization_id_brand_id_id')),
    )
    op.create_table(
        'reviews',
        sa.Column('brand_id', sa.BigInteger(), nullable=True),
        sa.Column('store_id', sa.BigInteger(), nullable=True),
        sa.Column('product_id', sa.BigInteger(), nullable=True),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('source', sa.String(length=80), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('fingerprint', sa.String(length=64), nullable=False),
        sa.Column('sentiment', sa.String(length=8), nullable=True),
        sa.Column('probability', sa.Float(), nullable=True),
        sa.Column('status', sa.String(length=12), server_default='pending', nullable=False),
        sa.Column('search_vector', postgresql.TSVECTOR(), sa.Computed("to_tsvector('french'::regconfig, text)", persisted=True), nullable=False),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("sentiment IN ('positive', 'negative')", name=op.f('ck_reviews_sentiment')),
        sa.CheckConstraint("status IN ('pending', 'processing', 'processed', 'failed')", name=op.f('ck_reviews_status')),
        sa.CheckConstraint('(sentiment IS NULL) = (probability IS NULL)', name=op.f('ck_reviews_sentiment_probability')),
        sa.CheckConstraint('brand_id IS NOT NULL OR (store_id IS NULL AND product_id IS NULL)', name=op.f('ck_reviews_brand_required')),
        sa.CheckConstraint('probability BETWEEN 0 AND 1', name=op.f('ck_reviews_probability')),
        sa.ForeignKeyConstraint(['organization_id', 'brand_id', 'product_id'], ['products.organization_id', 'products.brand_id', 'products.id'], name=op.f('fk_reviews_organization_id_brand_id_product_id_products')),
        sa.ForeignKeyConstraint(['organization_id', 'brand_id', 'store_id'], ['stores.organization_id', 'stores.brand_id', 'stores.id'], name=op.f('fk_reviews_organization_id_brand_id_store_id_stores')),
        sa.ForeignKeyConstraint(['organization_id', 'brand_id'], ['brands.organization_id', 'brands.id'], name=op.f('fk_reviews_organization_id_brand_id_brands')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_reviews_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_reviews')),
        sa.UniqueConstraint('organization_id', 'fingerprint', name=op.f('uq_reviews_organization_id_fingerprint')),
        sa.UniqueConstraint('organization_id', 'id', name=op.f('uq_reviews_organization_id_id')),
    )
    op.create_index('ix_reviews_org_brand_published', 'reviews', ['organization_id', 'brand_id', 'published_at'], unique=False)
    op.create_index('ix_reviews_org_product_published', 'reviews', ['organization_id', 'product_id', 'published_at'], unique=False)
    op.create_index('ix_reviews_org_published', 'reviews', ['organization_id', 'published_at'], unique=False)
    op.create_index('ix_reviews_org_status', 'reviews', ['organization_id', 'status'], unique=False)
    op.create_index('ix_reviews_org_store_published', 'reviews', ['organization_id', 'store_id', 'published_at'], unique=False)
    op.create_index('ix_reviews_search_vector', 'reviews', ['search_vector'], unique=False, postgresql_using='gin')
    op.create_table(
        'responses',
        sa.Column('review_id', sa.BigInteger(), nullable=False),
        sa.Column('proposed_text', sa.Text(), nullable=False),
        sa.Column('edited_text', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=12), server_default='draft', nullable=False),
        sa.Column('validated_by_user_id', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('validated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("(validated_by_user_id IS NULL) = (validated_at IS NULL) AND (status = 'draft' OR validated_at IS NOT NULL) AND (status = 'sent') = (sent_at IS NOT NULL)", name=op.f('ck_responses_validation_dates')),
        sa.CheckConstraint("status IN ('draft', 'validated', 'sent')", name=op.f('ck_responses_status')),
        sa.ForeignKeyConstraint(['organization_id', 'review_id'], ['reviews.organization_id', 'reviews.id'], name=op.f('fk_responses_organization_id_review_id_reviews'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id', 'validated_by_user_id'], ['memberships.organization_id', 'memberships.user_id'], name=op.f('fk_responses_organization_id_validated_by_user_id_memberships')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_responses_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_responses')),
    )
    op.create_index('ix_responses_org_review', 'responses', ['organization_id', 'review_id'], unique=False)
    op.create_index('ix_responses_org_validator', 'responses', ['organization_id', 'validated_by_user_id'], unique=False)
    op.create_table(
        'review_themes',
        sa.Column('organization_id', sa.BigInteger(), nullable=False),
        sa.Column('review_id', sa.BigInteger(), nullable=False),
        sa.Column('theme_id', sa.BigInteger(), nullable=False),
        sa.Column('score', sa.Float(), nullable=True),
        sa.CheckConstraint('score BETWEEN 0 AND 1', name=op.f('ck_review_themes_score')),
        sa.ForeignKeyConstraint(['organization_id', 'review_id'], ['reviews.organization_id', 'reviews.id'], name=op.f('fk_review_themes_organization_id_review_id_reviews'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id', 'theme_id'], ['themes.organization_id', 'themes.id'], name=op.f('fk_review_themes_organization_id_theme_id_themes'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_review_themes_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('organization_id', 'review_id', 'theme_id', name=op.f('pk_review_themes')),
    )
    op.create_index('ix_review_themes_org_theme', 'review_themes', ['organization_id', 'theme_id'], unique=False)


def downgrade() -> None:
    op.drop_table('review_themes')
    op.drop_table('responses')
    op.drop_table('reviews')
    op.drop_table('stores')
    op.drop_table('products')
    op.drop_table('usage_records')
    op.drop_table('themes')
    op.drop_table('memberships')
    op.drop_table('invitations')
    op.drop_table('brands')
    op.drop_table('api_keys')
    op.drop_table('alerts')
    op.drop_table('users')
    op.drop_table('organizations')
