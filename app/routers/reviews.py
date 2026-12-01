from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy.orm import joinedload

from app.models import ApiKey, Review, ReviewImport
from app.routers.integrations import external_key
from app.routers.web import (
    DB, ActiveMembership, Manager, ResourceId, check_csrf, manager_write, page, writing,
)
from app.schemas.reviews import MAX_CSV_BYTES, ImportResult, ReviewBatch, ReviewInput, ReviewState
from app.services.organizations import organization_query
from app.services.plans import PLANS
from app.services.quotas import monthly_usage
from app.services.review_csv import CSV_TEMPLATE, CsvError, parse_csv
from app.services.review_imports import import_reviews

router = APIRouter(prefix="/organization", tags=["Avis · Web"], include_in_schema=False)
api = APIRouter(prefix="/api/v1/reviews", tags=["Avis · API"])
ExternalKey = Annotated[ApiKey, Depends(external_key)]
Cursor = Annotated[int | None, Query(gt=0, le=2**63 - 1)]
PAGE_SIZE = 50
IMPORT_ERRORS = {
    401: {"description": "Clé API requise ou invalide"},
    413: {"description": "Corps JSON trop volumineux"},
}
STATUS_LABELS = {
    "pending": "En attente d’analyse", "processing": "Analyse en cours",
    "completed": "Analyse terminée", "failed": "Échec de l’analyse",
}


def quota_context(db: DB, actor: ActiveMembership) -> dict:
    return {
        "used": monthly_usage(db, actor.organization_id),
        "plan": PLANS[actor.organization.plan],
    }


def recent(db: DB, model, organization_id: int, before: int | None, *options):
    query = organization_query(model, organization_id)
    if before is not None:
        query = query.where(model.id < before)
    items = list(db.scalars(query.options(*options).order_by(model.id.desc()).limit(PAGE_SIZE + 1)))
    return items[:PAGE_SIZE], items[PAGE_SIZE - 1].id if len(items) > PAGE_SIZE else None


@router.get("/reviews")
def list_reviews(request: Request, actor: ActiveMembership, db: DB, before: Cursor = None):
    items, next_page = recent(
        db, Review, actor.organization_id, before, joinedload(Review.brand),
        joinedload(Review.store), joinedload(Review.product),
    )
    return page(
        request, "reviews.html", actor=actor, items=items, next_page=next_page,
        statuses=STATUS_LABELS, **quota_context(db, actor),
    )


def import_page(request, db, actor, before=None, result=None, error=None, status_code=200):
    history, next_page = recent(db, ReviewImport, actor.organization_id, before)
    return page(
        request, "review_import.html", status_code=status_code, actor=actor,
        history=history, next_page=next_page, result=result, error=error, **quota_context(db, actor),
    )


@router.get("/reviews/import")
def show_import(request: Request, actor: ActiveMembership, db: DB, before: Cursor = None):
    return import_page(request, db, actor, before)


@router.get("/reviews/template.csv")
def download_template(actor: ActiveMembership):
    return Response(
        CSV_TEMPLATE, media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="avis_modele.csv"'},
    )


@router.post("/reviews/import", dependencies=[Depends(check_csrf)])
def upload_csv(
    request: Request, actor: Manager, db: DB, file: Annotated[UploadFile, File()],
):
    content = file.file.read(MAX_CSV_BYTES + 1)
    if len(content) > MAX_CSV_BYTES:
        return import_page(request, db, actor, error="Le fichier dépasse 1 Mio.", status_code=413)
    try:
        rows, errors = parse_csv(content)
    except CsvError as error:
        return import_page(request, db, actor, error=str(error), status_code=422)
    actor = manager_write(actor, db)
    with writing(db):
        result = import_reviews(db, actor.organization_id, "csv", rows, errors)
    return import_page(request, db, actor, result=result)


def api_import(db: DB, key: ApiKey, rows: list[ReviewInput]) -> ImportResult:
    organization_id = key.organization_id
    # Libère le verrou de clé avant le verrou d’organisation utilisé par la révocation.
    db.commit()
    with writing(db):
        return import_reviews(db, organization_id, "api", list(enumerate(rows, start=1)))


@api.post("", response_model=ImportResult, summary="Importer un avis", responses=IMPORT_ERRORS)
def import_one(review: ReviewInput, key: ExternalKey, db: DB):
    return api_import(db, key, [review])


@api.post("/batch", response_model=ImportResult, summary="Importer jusqu’à 1 000 avis", responses=IMPORT_ERRORS)
def import_batch(batch: ReviewBatch, key: ExternalKey, db: DB):
    return api_import(db, key, batch.reviews)


@api.get(
    "/{review_id}", response_model=ReviewState, summary="Consulter le statut d’un avis",
    responses={401: {"description": "Clé API requise ou invalide"}, 404: {"description": "Avis introuvable"}},
)
def state(review_id: ResourceId, key: ExternalKey, db: DB, response: Response):
    review = db.scalar(
        organization_query(Review, key.organization_id).where(Review.id == review_id)
    )
    if review is None:
        raise HTTPException(404, "Avis introuvable.")
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return review
