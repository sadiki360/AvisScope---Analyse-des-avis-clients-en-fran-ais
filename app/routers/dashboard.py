from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from app.routers.web import DB, ActiveMembership, page
from app.services.dashboard import DashboardFilters, InvalidCatalogFilter, catalog_options, summarize_reviews, theme_options
from app.services.plans import PLANS
from app.services.quotas import monthly_usage

router = APIRouter(include_in_schema=False)
CHART_URL = "/static/vendor/chart-4.5.1.umd.min.js"
CHART_INTEGRITY = "sha384-jb8JQMbMoBUzgWatfe6COACi2ljcDdZQ2OxczGA3bGNeWe+6DChMTBJemed7ZnvJ"


@router.get("/organization/dashboard")
def dashboard(
    request: Request, actor: ActiveMembership, db: DB, filters: Annotated[DashboardFilters, Query()],
):
    organization_id = actor.organization_id
    plan = PLANS[actor.organization.plan]
    themes_enabled = "themes" in plan.features
    try:
        catalog = catalog_options(db, organization_id, filters)
        themes = theme_options(db, organization_id, filters, themes_enabled)
    except InvalidCatalogFilter:
        raise HTTPException(404, "Les filtres de catalogue sélectionnés sont indisponibles.") from None

    used = monthly_usage(db, organization_id)
    stats = summarize_reviews(db, organization_id, filters, themes_enabled=themes_enabled)
    if stats["theme_rows"]:
        detected = {name: (positive, negative) for name, positive, negative in stats["theme_rows"]}
        stats["theme_rows"] = [(theme.name, *detected.get(theme.name, (0, 0))) for theme in themes]
    return page(
        request, "dashboard.html", actor=actor, catalog=catalog, filters=filters, plan=plan,
        themes=themes, themes_enabled=themes_enabled,
        stats=stats, used=used,
        remaining=max(0, plan.monthly_reviews - used),
        chart_url=CHART_URL, chart_integrity=CHART_INTEGRITY,
    )
