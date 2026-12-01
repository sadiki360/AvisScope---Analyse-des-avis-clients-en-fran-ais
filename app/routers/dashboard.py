from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from app.routers.web import DB, ActiveMembership, page
from app.services.dashboard import DashboardFilters, InvalidCatalogFilter, catalog_options, summarize_reviews
from app.services.plans import PLANS
from app.services.quotas import monthly_usage

router = APIRouter(include_in_schema=False)
CHART_URL = "https://cdn.jsdelivr.net/npm/chart.js@4.5.1/dist/chart.umd.min.js"
CHART_INTEGRITY = "sha384-jb8JQMbMoBUzgWatfe6COACi2ljcDdZQ2OxczGA3bGNeWe+6DChMTBJemed7ZnvJ"


@router.get("/organization/dashboard")
def dashboard(
    request: Request, actor: ActiveMembership, db: DB, filters: Annotated[DashboardFilters, Query()],
):
    organization_id = actor.organization_id
    try:
        catalog = catalog_options(db, organization_id, filters)
    except InvalidCatalogFilter:
        raise HTTPException(404, "Les filtres de catalogue sélectionnés sont indisponibles.") from None

    plan = PLANS[actor.organization.plan]
    used = monthly_usage(db, organization_id)
    response = page(
        request, "dashboard.html", actor=actor, catalog=catalog, filters=filters, plan=plan,
        stats=summarize_reviews(db, organization_id, filters), used=used,
        remaining=max(0, plan.monthly_reviews - used),
        chart_url=CHART_URL, chart_integrity=CHART_INTEGRITY,
    )
    policy = response.headers["Content-Security-Policy"]
    response.headers["Content-Security-Policy"] = policy.replace(
        "script-src 'self';", f"script-src 'self' {CHART_URL};"
    )
    return response
