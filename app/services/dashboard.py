from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Brand, Product, Review, ReviewTheme, Store, Theme
from app.schemas.reviews import valid_text
from app.services.organizations import organization_query


class DashboardFilters(BaseModel):
    q: str | None = Field(None, max_length=200)
    start: date | None = None
    end: date | None = None
    brand_id: int | None = Field(None, gt=0, le=2**63 - 1)
    store_id: int | None = Field(None, gt=0, le=2**63 - 1)
    product_id: int | None = Field(None, gt=0, le=2**63 - 1)
    source: Literal["csv", "api"] | None = None
    sentiment: Literal["positive", "negative"] | None = None
    status: Literal["pending", "processing", "completed", "failed"] | None = None
    theme_id: int | None = Field(None, gt=0, le=2**63 - 1)

    @field_validator("q", mode="before")
    @classmethod
    def clean_query(cls, value):
        return (valid_text(value).strip() or None) if isinstance(value, str) else value

    @field_validator(
        "start", "end", "brand_id", "store_id", "product_id", "source", "sentiment", "status", "theme_id",
        mode="before",
    )
    @classmethod
    def empty_selection(cls, value):
        return None if value == "" else value

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.start and self.end and self.start > self.end:
            raise ValueError("La date de début doit précéder la date de fin.")
        return self


class InvalidCatalogFilter(ValueError):
    pass


def catalog_options(db: Session, organization_id: int, filters: DashboardFilters) -> dict:
    catalog = {}
    reference_brands = set()
    for model, field in ((Brand, "brand"), (Store, "store"), (Product, "product")):
        query = organization_query(model, organization_id).order_by(model.name)
        if model is not Brand:
            query = query.options(joinedload(model.brand))
        rows = list(db.scalars(query))
        selected_id = getattr(filters, f"{field}_id")
        if selected_id:
            selected = next((row for row in rows if row.id == selected_id), None)
            if selected is None:
                raise InvalidCatalogFilter
            reference_brands.add(selected.id if model is Brand else selected.brand_id)
        catalog[field] = rows
    if len(reference_brands) > 1:
        raise InvalidCatalogFilter
    return catalog


def theme_options(db, organization_id, filters, enabled):
    if not enabled:
        if filters.theme_id:
            raise InvalidCatalogFilter
        return []
    themes = list(db.scalars(organization_query(Theme, organization_id).order_by(Theme.name)))
    if filters.theme_id and not any(theme.id == filters.theme_id for theme in themes):
        raise InvalidCatalogFilter
    return themes


def review_conditions(organization_id: int, filters: DashboardFilters) -> list:
    conditions = [Review.organization_id == organization_id]
    if filters.q:
        conditions.append(Review.search_vector.op("@@")(func.plainto_tsquery("french", filters.q)))
    if filters.start:
        conditions.append(Review.published_at >= datetime.combine(filters.start, time.min, UTC))
    if filters.end:
        if filters.end == date.max:
            conditions.append(Review.published_at <= datetime.combine(filters.end, time.max, UTC))
        else:
            conditions.append(
                Review.published_at < datetime.combine(filters.end + timedelta(days=1), time.min, UTC)
            )
    for column in (Review.brand_id, Review.store_id, Review.product_id, Review.source, Review.sentiment, Review.status):
        if (value := getattr(filters, column.key)) is not None:
            conditions.append(column == value)
    if filters.theme_id is not None:
        conditions.append(select(ReviewTheme.review_id).where(
            ReviewTheme.organization_id == organization_id, ReviewTheme.review_id == Review.id,
            ReviewTheme.theme_id == filters.theme_id,
        ).exists())
    return conditions


def summarize_reviews(db: Session, organization_id: int, filters: DashboardFilters, *, themes_enabled=False) -> dict:
    conditions = review_conditions(organization_id, filters)
    analyzed = (Review.status == "completed") & Review.sentiment.is_not(None) & Review.probability.is_not(None)
    summary = db.execute(select(
        func.count().label("total"),
        func.count().filter(analyzed).label("analyzed"),
        func.count().filter(Review.status == "pending").label("pending"),
        func.count().filter(Review.status == "processing").label("processing"),
        func.count().filter(Review.status == "failed").label("failed"),
        func.count().filter(analyzed, Review.sentiment == "positive").label("positive"),
        func.count().filter(analyzed, Review.sentiment == "negative").label("negative"),
        func.min(Review.published_at).label("first"),
        func.max(Review.published_at).label("last"),
    ).select_from(Review).where(*conditions)).mappings().one()

    series = []
    sources = []
    sentiment_series = []
    comparisons = {}
    theme_rows = []
    granularity = "day"
    if summary["total"]:
        span = (summary["last"].date() - summary["first"].date()).days
        granularity = "day" if span <= 90 else "month" if span <= 1_095 else "year"
        bucket = func.date_trunc(granularity, func.timezone("UTC", Review.published_at)).label("bucket")
        formats = {"day": "%d/%m/%Y", "month": "%m/%Y", "year": "%Y"}
        series = [
            (period.strftime(formats[granularity]), count)
            for period, count in db.execute(
                select(bucket, func.count()).where(*conditions).group_by("bucket").order_by("bucket")
            )
        ]
        source_labels = {"csv": "CSV", "api": "API"}
        sources = [
            (source_labels.get(source, source), count)
            for source, count in db.execute(
                select(Review.source, func.count()).where(*conditions)
                .group_by(Review.source).order_by(Review.source)
            )
        ]
        if summary["analyzed"]:
            counts = [
                func.count().filter(Review.sentiment == sentiment)
                for sentiment in ("positive", "negative")
            ]
            sentiment_series = [
                (period.strftime(formats[granularity]), positive, negative)
                for period, positive, negative in db.execute(select(bucket, *counts).where(
                    *conditions, analyzed,
                ).group_by("bucket").order_by("bucket"))
            ]
            for model, reference, label in (
                (Brand, Review.brand_id, "marque"), (Store, Review.store_id, "magasin"),
                (Product, Review.product_id, "produit"),
            ):
                rows = db.execute(select(model.name, *counts).select_from(Review).join(
                    model, (model.organization_id == Review.organization_id) & (model.id == reference),
                ).where(*conditions, analyzed).group_by(model.id, model.name).order_by(
                    func.count().desc(), model.name, model.id,
                ).limit(12)).tuples().all()
                comparisons[label] = [tuple(row) for row in rows]
            if themes_enabled:
                rows = db.execute(select(Theme.name, *counts).select_from(Review).join(
                    ReviewTheme, (ReviewTheme.organization_id == Review.organization_id)
                    & (ReviewTheme.review_id == Review.id),
                ).join(
                    Theme, (Theme.organization_id == ReviewTheme.organization_id) & (Theme.id == ReviewTheme.theme_id),
                ).where(*conditions, analyzed).group_by(Theme.name).order_by(Theme.name)).tuples().all()
                theme_rows = [tuple(row) for row in rows]
    return dict(
        summary, series=series, sources=sources, granularity=granularity,
        sentiment_series=sentiment_series, comparisons=comparisons, theme_rows=theme_rows,
    )
