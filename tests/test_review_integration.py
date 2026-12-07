import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import RedisError
from rq import Queue, SimpleWorker
from rq.serializers import JSONSerializer
from sqlalchemy import func, select

from app.main import app
from app.models import Brand, Organization, Product, Review, ReviewImport, Store, UsageRecord
from app.schemas.reviews import MAX_CSV_BYTES, ReviewInput
from app.services.review_imports import import_reviews
from app.services.integrations import revoke_api_key
from app.services.quotas import reserve_monthly_reviews
from test_integration import csrf, identity, invitation, postgres, signup
from worker.analysis import AnalysisResult, process_review
from worker.queue import dispatch_pending


def test_revocation_between_authentication_and_import_is_respected(postgres, monkeypatch):
    from app.routers import reviews as router

    with TestClient(app, follow_redirects=False) as client:
        signup(client, "Révocation concurrente")
        headers = api_headers(client)
        key_info = client.get("/api/v1/identity", headers=headers).json()
        lock = router.lock_organization

        def revoke_before_lock(db, organization_id):
            with postgres.begin() as concurrent:
                revoke_api_key(concurrent, organization_id, key_info["key_id"])
            return lock(db, organization_id)

        monkeypatch.setattr(router, "lock_organization", revoke_before_lock)
        response = client.post("/api/v1/reviews", headers=headers, json={"text": "Avis après révocation"})
        assert response.status_code == 401
        with postgres() as db:
            assert not db.scalar(select(Review.id).where(Review.organization_id == key_info["organization_id"]))

pytestmark = pytest.mark.skipif(
    os.environ.get("AVISSCOPE_RUN_INTEGRATION") != "1",
    reason="Activer les tests sur les services locaux avec AVISSCOPE_RUN_INTEGRATION=1.",
)


def new_review(postgres):
    with postgres.begin() as db:
        organization = Organization(name="Organisation worker", plan="free")
        db.add(organization)
        db.flush()
        result = import_reviews(db, organization.id, "api", [(1, ReviewInput(text="Un avis de test"))])
        return organization.id, result.review_ids[0]


def new_queue():
    return Queue(
        f"avisscope-test-{uuid4().hex}", connection=Redis.from_url(os.environ["REDIS_URL"]),
        serializer=JSONSerializer,
    )


def snapshot(postgres, review_id):
    with postgres() as db:
        return db.get(Review, review_id)


def test_recovers_unsent_reviews_and_runs_native_worker(postgres, monkeypatch):
    monkeypatch.delenv("REVIEW_ANALYZER", raising=False)
    organization_id, review_id = new_review(postgres)
    queue = new_queue()
    address = urlsplit(os.environ["REDIS_URL"])
    unavailable = Queue(queue.name, connection=Redis(
        host=address.hostname, port=address.port or 6379, password=uuid4().hex, socket_timeout=3,
    ), serializer=JSONSerializer)
    with pytest.raises(RedisError):
        dispatch_pending(unavailable)
    assert snapshot(postgres, review_id).status == "pending"
    assert dispatch_pending(queue) == 1
    assert dispatch_pending(queue) == 0

    launcher = """
import sys
from os import environ
from redis import Redis
from rq import Queue
from rq.serializers import JSONSerializer
from worker.run import build_worker
queue = Queue(sys.argv[1], connection=Redis.from_url(environ["REDIS_URL"]), serializer=JSONSerializer)
build_worker(queue).work(burst=True)
"""
    completed = subprocess.run(
        [sys.executable, "-c", launcher, queue.name], capture_output=True, timeout=45
    )
    assert completed.returncode == 0, completed.stderr.decode(errors="replace")
    review = snapshot(postgres, review_id)
    assert review.status == "pending" and review.analysis_next_at is None
    assert review.sentiment is None and review.probability is None and review.analysis_attempts == 0
    assert dispatch_pending(queue) == 0
    assert process_review(organization_id + 1, review_id, 0) == "ignored"


def successful_analyzer(_text):
    # Valeur synthétique réservée à la base de test isolée.
    return AnalysisResult("positive", 0.75)


def test_failed_analysis_retries_then_completes_idempotently(postgres, monkeypatch):
    monkeypatch.setenv("REVIEW_ANALYZER", "builtins:int")
    organization_id, review_id = new_review(postgres)
    queue = new_queue()
    assert dispatch_pending(queue) >= 1
    SimpleWorker([queue], connection=queue.connection, serializer=queue.serializer).work(burst=True)
    with postgres.begin() as db:
        review = db.get(Review, review_id)
        assert review.status == "pending" and review.analysis_attempts == 1
        assert review.analysis_error == "analysis_failed"
        assert review.sentiment is None
        review.analysis_next_at = datetime.now(UTC) - timedelta(seconds=1)
    monkeypatch.setenv("REVIEW_ANALYZER", f"{__name__}:successful_analyzer")
    assert dispatch_pending(queue) >= 1
    SimpleWorker([queue], connection=queue.connection, serializer=queue.serializer).work(burst=True)
    review = snapshot(postgres, review_id)
    assert (review.status, review.sentiment, review.probability) == ("completed", "positive", 0.75)
    assert review.analysis_error is None and review.analysis_attempts == 2
    assert process_review(organization_id, review_id, 1) == "ignored"


def test_worker_limits_attempts_and_recovers_expired_lease(postgres, monkeypatch):
    monkeypatch.setenv("REVIEW_ANALYZER", "builtins:int")
    organization_id, review_id = new_review(postgres)
    with postgres.begin() as db:
        row = db.get(Review, review_id)
        row.status = "processing"
        row.analysis_attempts = 1
        row.analysis_next_at = datetime.now(UTC) - timedelta(seconds=1)
    assert process_review(organization_id, review_id, 0) == "ignored"
    assert process_review(organization_id, review_id, 1) == "pending"
    assert process_review(organization_id, review_id, 2) == "ignored"
    with postgres.begin() as db:
        row = db.get(Review, review_id)
        row.analysis_next_at = datetime.now(UTC) - timedelta(seconds=1)
    assert process_review(organization_id, review_id, 2) == "failed"
    assert process_review(organization_id, review_id, 3) == "ignored"
    row = snapshot(postgres, review_id)
    assert row.analysis_attempts == 3 and row.sentiment is None and row.probability is None


def api_headers(client):
    response = client.post("/organization/api-keys", data={
        "csrf": csrf(client, "/organization/api-keys"), "name": "Tests avis",
    })
    assert response.status_code == 201
    return {"Authorization": "Bearer " + re.search(r"avs_[A-Za-z0-9_-]{43}", response.text).group()}


def upload(client, raw, csrf_token):
    return client.post("/organization/reviews/import", data={"csrf": csrf_token}, files={
        "file": ("avis.csv", raw, "text/csv")
    })


def test_csv_import_history_quota_and_permissions(postgres):
    with TestClient(app, follow_redirects=False) as owner, TestClient(app, follow_redirects=False) as guest:
        owner_email = signup(owner, "TechStore test isolé")
        guest_email = signup(guest, "Entreprise témoin")
        with postgres.begin() as db:
            _, organization_id = identity(db, owner_email)
            brand = Brand(organization_id=organization_id, name="TechStore Electronics")
            db.add(brand)
            db.flush()
            db.add_all([
                Store(organization_id=organization_id, brand_id=brand.id, name="Casablanca Centre"),
                Product(organization_id=organization_id, brand_id=brand.id, name="Smartphone X1"),
            ])
        path = "/organization/reviews/import"
        token = csrf(owner, path)
        assert owner.get("/organization/reviews/template.csv").headers["content-disposition"].startswith(
            "attachment"
        )
        raw = (
            "text,external_id,brand,store,product\n"
            "Très bon écran,a,TechStore Electronics,Casablanca Centre,Smartphone X1\n"
            "Même identifiant,a,,,\n"
            "Avis sans marque,,Fantôme,,\n"
        )
        response = upload(owner, raw.encode("utf-8-sig"), token)
        assert response.status_code == 200
        assert "1</strong> importés" in response.text and "1</strong> rejetés" in response.text
        assert "1</strong> doublons" in response.text and "Ligne 4" in response.text
        listing = owner.get("/organization/reviews").text
        assert "Très bon écran" in listing and "Casablanca Centre · Smartphone X1" in listing
        guest_list = guest.get("/organization/reviews")
        assert guest_list.status_code == 200 and "Très bon écran" not in guest_list.text
        assert upload(owner, b"titre\ninvalide", token).status_code == 422
        assert upload(owner, b"x" * (MAX_CSV_BYTES + 20_000), token).status_code == 413

        join_token = invitation(owner, guest_email)
        accept_path = "/invitations/accept"
        assert guest.post(accept_path, data={
            "csrf": csrf(guest, accept_path), "token": join_token,
        }).status_code == 303
        assert upload(guest, b"text\nbonjour\n", csrf(guest, path)).status_code == 403

    with postgres() as db:
        _, organization_id = identity(db, owner_email)
        batch = db.scalar(select(ReviewImport).where(ReviewImport.organization_id == organization_id))
        assert (batch.imported, batch.rejected, batch.duplicates) == (1, 1, 1)
        assert db.scalar(select(UsageRecord.review_count).where(
            UsageRecord.organization_id == organization_id
        )) == 1


def test_rest_import_status_isolation_and_cross_channel_dedup(postgres):
    with TestClient(app, follow_redirects=False) as first, TestClient(app, follow_redirects=False) as second:
        signup(first, "API organisation A")
        signup(second, "API organisation B")
        headers = api_headers(first)
        other = api_headers(second)
        path = "/api/v1/reviews"
        assert first.post(path, json={"text": "sans clé"}).status_code == 401
        assert first.post(path, json={"text": " ", "organization_id": 15}, headers=headers).status_code == 422
        response = first.post(path, json={"text": "Très satisfait", "external_id": "q-1"}, headers=headers)
        assert response.status_code == 200
        result = response.json()
        assert result["imported"] == 1
        item = f"{path}/{result['review_ids'][0]}"
        assert first.get(item, headers=other).status_code == 404
        state = first.get(item, headers=headers).json()
        assert state["status"] == "pending" and state["probability"] is None
        response = first.post(path + "/batch", headers=headers, json={"reviews": [
            {"text": "Mise à jour", "external_id": "q-1"},
            {"text": "Livraison correcte", "published_at": "2026-11-25"},
            {"text": "Mauvaise référence", "store": "Inconnu"},
        ]})
        assert response.status_code == 200
        result = response.json()
        assert (result["imported"], result["rejected"], result["duplicates"]) == (1, 1, 1)
        response = upload(first, b"text,external_id\nCopie,q-1\n", csrf(first, "/organization/reviews/import"))
        assert "1</strong> doublons" in response.text
        assert second.post(path, json={"text": "Avis", "external_id": "q-1"}, headers=other).json()["imported"] == 1


def test_concurrent_imports_and_quota_rejection_are_atomic(postgres):
    with postgres.begin() as db:
        org = Organization(name="Quota import", plan="free")
        db.add(org)
        db.flush()
        org_id = org.id
        reserve_monthly_reviews(db, org_id, 999)
    start = Barrier(2)

    def import_same(_):
        with postgres.begin() as db:
            start.wait(timeout=10)
            return import_reviews(db, org_id, "api", [(1, ReviewInput(text="Même avis"))])

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(import_same, range(2)))
    assert sorted((result.imported, result.duplicates, result.rejected) for result in results) == [
        (0, 1, 0), (1, 0, 0)
    ]
    with postgres.begin() as db:
        result = import_reviews(db, org_id, "api", [
            (1, ReviewInput(text="Même avis")), (2, ReviewInput(text="Au-delà du quota")),
        ])
        assert (result.imported, result.duplicates, result.rejected) == (0, 1, 1)
    with postgres() as db:
        assert db.scalar(select(UsageRecord.review_count).where(UsageRecord.organization_id == org_id)) == 1_000
        assert db.scalar(select(func.count()).select_from(Review).where(Review.organization_id == org_id)) == 1
