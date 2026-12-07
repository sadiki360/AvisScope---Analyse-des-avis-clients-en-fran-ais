from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryFile
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import Field
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import joinedload
from starlette.background import BackgroundTask

from sqlalchemy import select

from app.models import ApiKey, Review, ReviewImport, ReviewTheme, Theme
from app.routers.integrations import external_key
from app.routers.web import (
    DB, ActiveMembership, Manager, ResourceId, check_csrf, manager_write, page, writing,
)
from app.schemas.reviews import MAX_CSV_BYTES, ImportResult, ReviewBatch, ReviewInput, ReviewState
from app.services.access import lock_organization
from app.services.organizations import organization_query
from app.services.dashboard import (
    DashboardFilters, InvalidCatalogFilter, catalog_options, review_conditions, theme_options,
)
from app.services.plans import PLANS
from app.services.quotas import monthly_usage
from app.services.review_csv import CSV_TEMPLATE, CsvError, parse_csv
from app.services.review_exports import export_query, write_export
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


class ReviewListFilters(DashboardFilters):
    before: int | None = Field(None, gt=0, le=2**63 - 1)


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
def list_reviews(
    request: Request, actor: ActiveMembership, db: DB, filters: Annotated[ReviewListFilters, Query()],
):
    org_id = actor.organization_id
    features = PLANS[actor.organization.plan].features
    themes_enabled = "themes" in features
    try:
        catalog = catalog_options(db, org_id, filters)
        themes = theme_options(db, org_id, filters, themes_enabled)
    except InvalidCatalogFilter:
        raise HTTPException(404, "Les filtres sélectionnés sont indisponibles.") from None
    query = select(Review).where(*review_conditions(org_id, filters))
    if filters.before is not None:
        query = query.where(Review.id < filters.before)
    items = list(db.scalars(query.options(
        joinedload(Review.brand), joinedload(Review.store), joinedload(Review.product),
    ).order_by(Review.id.desc()).limit(PAGE_SIZE + 1)))
    next_page = items[PAGE_SIZE - 1].id if len(items) > PAGE_SIZE else None
    items = items[:PAGE_SIZE]
    detected = {}
    if themes_enabled and items:
        for review_id, name in db.execute(select(ReviewTheme.review_id, Theme.name).join(
            Theme, (Theme.organization_id == ReviewTheme.organization_id) & (Theme.id == ReviewTheme.theme_id),
        ).where(ReviewTheme.organization_id == org_id, ReviewTheme.review_id.in_([item.id for item in items]))
            .order_by(Theme.name)):
            detected.setdefault(review_id, []).append(name)
    next_url = "?" + urlencode(
        filters.model_dump(mode="json", exclude_none=True) | {"before": next_page}
    ) if next_page else None
    return page(
        request, "reviews.html", actor=actor, items=items, next_url=next_url,
        filters=filters, catalog=catalog, themes=themes, themes_enabled=themes_enabled, detected=detected,
        responses_enabled="responses" in features, statuses=STATUS_LABELS, **quota_context(db, actor),
        export_query_string=urlencode(filters.model_dump(mode="json", exclude_none=True, exclude={"before"})),
    )


@router.get("/reviews/export/{file_format}")
def export_reviews(
    file_format: Literal["csv", "xlsx"], actor: ActiveMembership, db: DB,
    filters: Annotated[DashboardFilters, Query()],
):
    org_id = actor.organization_id
    features = PLANS[actor.organization.plan].features
    try:
        catalog_options(db, org_id, filters)
        theme_options(db, org_id, filters, "themes" in features)
    except InvalidCatalogFilter:
        raise HTTPException(404, "Les filtres sélectionnés sont indisponibles.") from None
    columns, statement = export_query(org_id, filters, features)
    output = TemporaryFile(dir=Path.cwd())
    try:
        with db.execute(statement.execution_options(yield_per=500)) as rows:
            write_export(output, file_format, columns, rows)
        db.rollback()
        output.seek(0)
    except BaseException:
        output.close()
        raise
    name = f"avisscope-avis-{datetime.now(UTC):%Y-%m-%d}.{file_format}"
    return StreamingResponse(
        iter(lambda: output.read(65536), b""),
        media_type="text/csv; charset=utf-8" if file_format == "csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        },
        background=BackgroundTask(output.close),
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
    organization_id, key_id = key.organization_id, key.id
    # Libère le verrou de clé avant le verrou d’organisation utilisé par la révocation.
    db.commit()
    with writing(db):
        lock_organization(db, organization_id)
        valid = db.scalar(select(ApiKey.id).where(
            ApiKey.organization_id == organization_id, ApiKey.id == key_id, ApiKey.status == "active",
        ))
        if valid is None:
            raise HTTPException(401, "Clé API invalide.", headers={"WWW-Authenticate": "Bearer"})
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
