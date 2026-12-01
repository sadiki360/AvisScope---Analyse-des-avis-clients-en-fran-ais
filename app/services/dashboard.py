from datetime import UTC, date, datetime, time, timedelta

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Brand, Product, Review, Store
from app.services.organizations import organization_query


class DashboardFilters(BaseModel):
    start: date | None = None
    end: date | None = None
    brand_id: int | None = Field(None, gt=0, le=2**63 - 1)
    store_id: int | None = Field(None, gt=0, le=2**63 - 1)
    product_id: int | None = Field(None, gt=0, le=2**63 - 1)

    @field_validator("start", "end", "brand_id", "store_id", "product_id", mode="before")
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


def review_conditions(organization_id: int, filters: DashboardFilters) -> list:
    conditions = [Review.organization_id == organization_id]
    if filters.start:
        conditions.append(Review.published_at >= datetime.combine(filters.start, time.min, UTC))
    if filters.end:
        if filters.end == date.max:
            conditions.append(Review.published_at <= datetime.combine(filters.end, time.max, UTC))
        else:
            conditions.append(
                Review.published_at < datetime.combine(filters.end + timedelta(days=1), time.min, UTC)
            )
    for column in (Review.brand_id, Review.store_id, Review.product_id):
        if (value := getattr(filters, column.key)) is not None:
            conditions.append(column == value)
    return conditions


def summarize_reviews(db: Session, organization_id: int, filters: DashboardFilters) -> dict:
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
    return dict(summary, series=series, sources=sources, granularity=granularity)
