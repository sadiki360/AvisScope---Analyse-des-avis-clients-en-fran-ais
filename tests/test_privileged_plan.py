import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Membership, Review, User
from app.services.plans import can_manage_privileged_plan
from app.services.quotas import monthly_usage, reserve_monthly_reviews
from test_integration import csrf, identity, postgres, review_for, signup

PLAN = "/organization/plan"


@pytest.mark.parametrize(("email", "account", "role", "allowed"), [
    (" OWNER@example.com ", "12", "owner", True),
    ("owner@example.com", "13", "owner", False),
    ("other@example.com", "12", "owner", False),
    ("", "12", "owner", False),
    ("owner@example.com", "", "owner", False),
    ("owner@example.com", "12", "admin", False),
    ("owner@example.com", "12", "member", False),
])
def test_privileged_identity_requires_both_configuration_values(monkeypatch, email, account, role, allowed):
    monkeypatch.setenv("AVISSCOPE_PRIVILEGED_EMAIL", email)
    monkeypatch.setenv("AVISSCOPE_PRIVILEGED_USER_ID", account)
    user = User(id=12, email="owner@example.com")
    actor = Membership(user_id=12, organization_id=20, role=role)
    assert can_manage_privileged_plan(user, actor) is allowed


@pytest.mark.skipif(os.getenv("AVISSCOPE_RUN_INTEGRATION") != "1", reason="Base de test isolée requise.")
def test_privileged_plan_change_and_backfill_preserve_quota_and_scope(postgres, monkeypatch):
    with TestClient(app, follow_redirects=False) as owner, TestClient(app, follow_redirects=False) as other:
        owner_email = signup(owner, "Abonnement autorisé")
        other_email = signup(other, "Organisation témoin")
        with postgres.begin() as db:
            user_id, org_id = identity(db, owner_email)
            _, other_org = identity(db, other_email)
            db.add(Membership(user_id=user_id, organization_id=other_org, role="admin"))
            reserve_monthly_reviews(db, org_id, 2)
            db.add_all([
                review_for(org_id, "1" * 64, status="completed", sentiment="positive", probability=.9),
                review_for(org_id, "2" * 64, status="completed", sentiment="positive", probability=.9,
                           themes_model_version="already-enriched"),
                review_for(other_org, "3" * 64, status="completed", sentiment="positive", probability=.9),
            ])
        monkeypatch.setenv("AVISSCOPE_PRIVILEGED_EMAIL", owner_email)
        monkeypatch.delenv("AVISSCOPE_PRIVILEGED_USER_ID", raising=False)
        data = {"csrf": csrf(owner, PLAN), "target": "pro", "confirmed": "true"}
        assert "confirmation de l’identifiant du compte" in owner.get(PLAN).text
        assert owner.post(PLAN + "/change", data=data).status_code == 403
        monkeypatch.setenv("AVISSCOPE_PRIVILEGED_USER_ID", str(user_id))
        assert "Activer gratuitement le plan Pro" in owner.get(PLAN).text
        assert "Passer au plan Pro" in other.get(PLAN).text
        assert other.post(PLAN + "/change", data=data | {"csrf": csrf(other, PLAN), "email": owner_email}).status_code == 403
        assert owner.post(PLAN + "/change", data=data | {"csrf": "invalid"}).status_code == 403
        assert owner.post(PLAN + "/change", data=data | {"confirmed": "false"}).status_code == 422
        assert owner.post(PLAN + "/change", data=data).status_code == 303
        assert "Plan Pro" in owner.get(PLAN).text
        assert owner.post(PLAN + "/reanalyze", data=data).status_code == 303
        assert owner.post(PLAN + "/reanalyze", data=data).status_code == 303
        assert owner.post(PLAN + "/change", data=data | {"target": "free"}).status_code == 303
        assert "Plan Gratuit" in owner.get(PLAN).text
        assert owner.post(PLAN + "/reanalyze", data=data).status_code == 403
        assert owner.post("/account/organization", data={
            "csrf": csrf(owner, "/account"), "organization_id": other_org,
        }).status_code == 303
        assert owner.post(PLAN + "/change", data=data | {"csrf": csrf(owner, PLAN)}).status_code == 403
        with postgres() as db:
            first, second, foreign = db.scalars(select(Review).order_by(Review.fingerprint)).all()
            assert (first.status, first.analysis_epoch, first.sentiment) == ("pending", 1, "positive")
            assert (second.status, second.themes_model_version) == ("completed", "already-enriched")
            assert foreign.status == "completed"
            assert monthly_usage(db, org_id) == 2
