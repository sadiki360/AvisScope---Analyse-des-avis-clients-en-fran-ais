import json
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from rq import SimpleWorker
from sqlalchemy import func, select

from app.main import app
from app.models import Alert, Membership, Organization, Response, Review, ReviewAlert, ReviewTheme, Theme, UsageRecord
from app.services.intelligence import detect_spike, rise_probability, suggest_reply
from test_integration import csrf, identity, postgres, review_for, signup
from test_review_integration import api_headers, new_queue, upload
from worker.analysis import ML_ANALYZER, process_review
from worker.queue import dispatch_pending

integration = pytest.mark.skipif(
    os.getenv("AVISSCOPE_RUN_INTEGRATION") != "1", reason="Services PostgreSQL et Redis isolés requis."
)
real_models = pytest.mark.skipif(
    os.getenv("AVISSCOPE_TEST_MODELS") != "1", reason="Artefacts locaux et environnement Worker requis."
)


def test_reply_combines_context_and_topics_without_repeating_raw_text():
    review = SimpleNamespace(
        text="Numéro de commande 123456, et maintenant ?", sentiment="negative",
        brand=None, store=None, product=SimpleNamespace(name="Smartphone X1"),
    )
    initial = suggest_reply(review, ["livraison", "service"])
    assert "Smartphone X1" in initial and "livraison" in initial and "accompagnement" in initial
    assert "123456" not in initial and "en privé" in initial
    assert initial != suggest_reply(review, ["livraison", "service"], variant=1)
    review.sentiment = "positive"
    assert "ravis" in suggest_reply(review, [])


def test_spike_probability_uses_volume_and_direction():
    assert rise_probability(3, 4, 1, 4) is None
    assert rise_probability(30, 40, 20, 100) < 0.01
    assert rise_probability(8, 40, 20, 100) == pytest.approx(0.5)
    assert rise_probability(20, 100, 30, 40) > 0.99


@real_models
def test_models_verify_digest_and_reuse_loaded_pipelines(tmp_path):
    from worker.ml_analyzer import DEFAULT_THEMES, model

    first = model(DEFAULT_THEMES, "themes")
    assert model(DEFAULT_THEMES, "themes") is first
    (tmp_path / "manifest.json").write_bytes((DEFAULT_THEMES / "manifest.json").read_bytes())
    (tmp_path / "pipeline.joblib").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="SHA-256"):
        model(tmp_path, "themes")
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    manifest["runtime"]["scikit-learn"] = "0.0"
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="scikit-learn"):
        model(tmp_path, "themes")
    with pytest.raises(FileNotFoundError):
        model(tmp_path / "missing", "sentiment")


@integration
def test_spike_persists_once_and_is_isolated(postgres):
    with postgres.begin() as db:
        organization = Organization(name="Pic test", plan="pro")
        other = Organization(name="Pic autre", plan="pro")
        db.add_all([organization, other])
        db.flush()
        now = datetime.now(UTC)
        for count, negative, analyzed_at in (
            (80, 15, now - timedelta(days=2)), (30, 25, now - timedelta(hours=1)),
        ):
            for index in range(count):
                review = review_for(
                    organization.id, f"{count:032x}{index:032x}", status="completed",
                    sentiment="negative" if index < negative else "positive", probability=.9,
                )
                review.analyzed_at = analyzed_at
                db.add(review)
        for org in (organization, other):
            candidate = SimpleNamespace(organization_id=org.id, analyzed_at=now)
            detect_spike(db, candidate, 20)
            detect_spike(db, candidate, 20)
        alerts = list(db.scalars(select(Alert)))
        assert len(alerts) == 1 and alerts[0].organization_id == organization.id
        assert alerts[0].volume == 30 and alerts[0].p_value <= .01


@integration
@real_models
def test_real_pipeline_dashboard_alerts_replies_and_permissions(postgres, monkeypatch):
    monkeypatch.setenv("REVIEW_ANALYZER", ML_ANALYZER)
    alerts_path = "/organization/alerts"
    dashboard_path = "/organization/dashboard"
    negative = "Livraison en retard de trois semaines, colis abîmé et service client catastrophique."
    with TestClient(app, follow_redirects=False) as owner, TestClient(app, follow_redirects=False) as other:
        email = signup(owner, "Phase 9 Pro")
        other_email = signup(other, "Phase 9 Gratuit")
        owners_api = api_headers(owner)
        others_api = api_headers(other)
        with postgres.begin() as db:
            _, org_id = identity(db, email)
            other_user, other_org_id = identity(db, other_email)
            db.get(Organization, org_id).plan = "pro"
            db.add(Membership(organization_id=org_id, user_id=other_user, role="member"))
            theme_id = db.scalar(select(Theme.id).where(Theme.organization_id == org_id, Theme.name == "livraison"))
            foreign_theme = db.scalar(select(Theme.id).where(Theme.organization_id == other_org_id))
        token = csrf(owner, alerts_path)
        rule = {"csrf": token, "enabled": "true", "threshold": "0", "theme": theme_id, "minimum_volume": 20}
        assert owner.post(alerts_path + "/rule", data=rule | {"theme": foreign_theme}).status_code == 404
        assert owner.post(alerts_path + "/rule", data=rule | {"csrf": "invalid"}).status_code == 403
        assert owner.post(alerts_path + "/rule", data=rule).status_code == 303
        assert other.get(alerts_path).status_code == 403
        assert upload(owner, ("text\n" + '"' + negative + '"' + "\n").encode(),
                      csrf(owner, "/organization/reviews/import")).status_code == 200
        for review_text in (
            "Excellent produit, je suis très satisfait de mon achat !",
            "Le produit est disponible en noir et en blanc.",
            "Le produit est excellent, mais la livraison était très en retard.",
        ):
            result = owner.post("/api/v1/reviews", headers=owners_api, json={"text": review_text})
            assert result.status_code == 200 and result.json()["imported"] == 1
        result = other.post("/api/v1/reviews", headers=others_api, json={"text": negative})
        assert result.json()["imported"] == 1
        queue = new_queue()
        assert dispatch_pending(queue) == 5
        assert dispatch_pending(queue) == 0
        SimpleWorker([queue], connection=queue.connection, serializer=queue.serializer).work(burst=True)
        with postgres() as db:
            pro_reviews = list(db.scalars(select(Review).where(Review.organization_id == org_id)))
            free_review = db.scalar(select(Review).where(Review.organization_id == other_org_id))
            assert len(pro_reviews) == 4
            for review in [*pro_reviews, free_review]:
                assert review.status == "completed" and review.analyzed_at.tzinfo is not None
                assert review.sentiment in {"positive", "negative"} and 0 <= review.probability <= 1
                assert review.sentiment_model_version.startswith("combined@")
            assert all(review.themes_model_version.startswith("pseudo-v1@") for review in pro_reviews)
            positive = next(review for review in pro_reviews if review.text.startswith("Excellent"))
            assert "qualité" in db.scalars(select(Theme.name).join(
                ReviewTheme, (ReviewTheme.organization_id == Theme.organization_id) & (ReviewTheme.theme_id == Theme.id),
            ).where(ReviewTheme.organization_id == org_id, ReviewTheme.review_id == positive.id)).all()
            assert free_review.themes_model_version is None
            assert not db.scalar(select(ReviewTheme.review_id).where(ReviewTheme.organization_id == other_org_id))
            assert db.scalar(select(UsageRecord.review_count).where(UsageRecord.organization_id == org_id)) == 4
            flagged = next(review for review in pro_reviews if review.text == negative)
            assert flagged.sentiment == "negative"
            alert_id = db.scalar(select(ReviewAlert.id).where(
                ReviewAlert.organization_id == org_id, ReviewAlert.review_id == flagged.id,
            ))
            assert alert_id
            review_id = flagged.id
            free_id = free_review.id
        assert process_review(org_id, review_id, 0) == "ignored"
        dashboard = owner.get(dashboard_path)
        assert dashboard.status_code == 200 and 'id="kpi-analyzed">4<' in dashboard.text
        assert 'data-chart="theme-sentiments"' in dashboard.text
        filtered = owner.get("/organization/reviews", params={"source": "csv", "theme_id": theme_id})
        assert filtered.status_code == 200 and negative in filtered.text and "disponible en noir" not in filtered.text
        assert other.get(dashboard_path, params={"theme_id": theme_id}).status_code == 404
        assert other.get(f"/organization/reviews/{free_id}/reply").status_code == 403
        reply_path = f"/organization/reviews/{review_id}/reply"
        assert owner.get(f"/organization/reviews/{free_id}/reply").status_code == 404
        assert owner.post(reply_path, data={"csrf": token, "action": "generate"}).status_code == 303
        assert "conditions de livraison" in owner.get(reply_path).text
        assert owner.post(reply_path, data={"csrf": token, "action": "save", "edited": "Notre brouillon"}).status_code == 303
        assert owner.post(reply_path, data={"csrf": token, "action": "generate"}).status_code == 303
        assert "Notre brouillon" in owner.get(reply_path).text
        alert_path = f"{alerts_path}/review/{alert_id}"
        assert "alertes non lues" in owner.get(alerts_path).text
        assert owner.post(alert_path, data={"csrf": token, "status": "acknowledged"}).status_code == 303
        assert owner.post(alert_path, data={"csrf": token, "status": "closed"}).status_code == 303
        with postgres() as db:
            draft = db.scalar(select(Response).where(Response.organization_id == org_id, Response.review_id == review_id))
            assert draft.status == "draft" and draft.sent_at is None and draft.edited_text == "Notre brouillon"
            assert db.scalar(select(func.count()).select_from(ReviewAlert).where(ReviewAlert.review_id == review_id)) == 1
        assert other.post("/account/organization", data={
            "csrf": csrf(other, "/account"), "organization_id": org_id,
        }).status_code == 303
        assert other.get(alerts_path).status_code == 200
        member_token = csrf(other, alerts_path)
        assert other.post(alert_path, data={"csrf": member_token, "status": "closed"}).status_code == 403
        assert other.post(reply_path, data={"csrf": member_token, "action": "generate"}).status_code == 403
