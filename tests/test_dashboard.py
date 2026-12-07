import os
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.models import Brand, Membership, Product, Store
from app.services.dashboard import DashboardFilters
from app.services.quotas import reserve_monthly_reviews
from test_integration import csrf, identity, postgres, review_for, signup

PATH = "/organization/dashboard"
integration = pytest.mark.skipif(
    os.environ.get("AVISSCOPE_RUN_INTEGRATION") != "1",
    reason="Activer les tests sur la base PostgreSQL dédiée.",
)


def test_dashboard_filters_accept_blank_controls_and_validate_dates():
    assert DashboardFilters(start="", end="", brand_id="", store_id="", product_id="") == DashboardFilters()
    with pytest.raises(ValidationError):
        DashboardFilters(start="2026-11-25", end="2026-11-24")
    with pytest.raises(ValidationError):
        DashboardFilters(store_id=-1)


def test_dashboard_requires_authentication():
    with TestClient(app) as client:
        assert client.get(PATH).status_code == 401


@integration
def test_dashboard_filters_aggregates_and_catalog_isolation(postgres):
    with (
        TestClient(app, follow_redirects=False) as owner,
        TestClient(app, follow_redirects=False) as other,
    ):
        email = signup(owner, "Catalogue A")
        other_email = signup(other, "Catalogue B")
        with postgres.begin() as db:
            _, organization_id = identity(db, email)
            other_user, other_id = identity(db, other_email)
            db.add(Membership(organization_id=organization_id, user_id=other_user, role="member"))
            brand = Brand(organization_id=organization_id, name="Marque A")
            foreign_brand = Brand(organization_id=other_id, name="Marque confidentielle")
            db.add_all([brand, foreign_brand])
            db.flush()
            store = Store(organization_id=organization_id, brand_id=brand.id, name="Magasin A")
            product = Product(organization_id=organization_id, brand_id=brand.id, name="Produit A")
            db.add_all([store, product])
            db.flush()
            scoped = {"brand_id": brand.id, "store_id": store.id, "product_id": product.id}
            previous = review_for(
                organization_id, "1" * 64, **scoped
            )
            previous.published_at = datetime(2026, 10, 15, 0, 0, tzinfo=UTC)
            completed = review_for(
                organization_id, "2" * 64, status="completed",
                sentiment="positive", probability=.9, **scoped,
            )
            completed.published_at = datetime(2026, 10, 15, 23, 59, tzinfo=UTC)
            outside = review_for(organization_id, "3" * 64, status="failed", **scoped)
            outside.published_at = datetime(2026, 10, 16, 0, 0, tzinfo=UTC)
            foreign_review = review_for(other_id, "4" * 64, brand_id=foreign_brand.id)
            foreign_review.published_at = previous.published_at
            previous.source = foreign_review.source = "csv"
            completed.source = outside.source = "api"
            db.add_all([previous, completed, outside, foreign_review])
            reserve_monthly_reviews(db, organization_id, 12)
            foreign_brand_id = foreign_brand.id

        result = owner.get(PATH, params=scoped | {"start": "2026-10-15", "end": "2026-10-15"})
        assert result.status_code == 200
        assert 'id="kpi-total">2<' in result.text
        assert 'id="kpi-analyzed">1<' in result.text and 'id="kpi-pending">1<' in result.text
        assert 'id="kpi-used">12<' in result.text and 'id="kpi-remaining">988<' in result.text
        assert "<th scope=\"row\">CSV</th>" in result.text and "<th scope=\"row\">API</th>" in result.text
        assert "15/10/2026" in result.text and "16/10/2026" not in result.text
        assert "Marque confidentielle" not in result.text
        assert "Indisponible dans le schéma actuel" in result.text
        assert 'aria-current="page"' in result.text and "sha384-" in result.text
        assert 'src="/static/vendor/chart-4.5.1.umd.min.js"' in result.text
        assert "https://" not in result.headers["Content-Security-Policy"]
        assert "/static/vendor/chart-4.5.1.umd.min.js" not in owner.get("/organization").text

        assert owner.get(PATH, params={"brand_id": foreign_brand_id}).status_code == 404
        assert owner.get(PATH, params={"start": "2026-10-17", "end": "2026-10-15"}).status_code == 422
        blank = owner.get(PATH, params={"start": "", "end": "", "brand_id": "", "store_id": "", "product_id": ""})
        assert 'id="kpi-total">3<' in blank.text and "Échecs · 1" in blank.text

        empty = owner.get(PATH, params={"start": "2026-10-17"})
        assert 'id="kpi-total">0<' in empty.text and 'id="kpi-used">12<' in empty.text
        assert "Aucun avis analysé" in empty.text and "data-chart=" not in empty.text
        assert 'id="kpi-total">1<' in other.get(PATH).text

        switched = other.post("/account/organization", data={
            "csrf": csrf(other, "/account"), "organization_id": organization_id,
        })
        assert switched.status_code == 303 and switched.headers["location"] == PATH
        member = other.get(PATH)
        assert member.status_code == 200 and 'id="kpi-total">3<' in member.text
        assert "href=\"/organization/api-keys\"" not in member.text
