"""Organization-scoped tabular exports."""

import csv
from datetime import UTC, datetime
from io import StringIO
from itertools import dropwhile
from pathlib import Path
from unicodedata import category, normalize

from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from xlsxwriter import Workbook

from app.models import Brand, Product, Response, Review, ReviewTheme, Store, Theme
from app.services.dashboard import review_conditions

BASE_COLUMNS = (
    "id", "texte", "source", "publication_utc", "importation_utc", "marque", "magasin",
    "produit", "statut", "sentiment", "probabilite", "analyse_utc", "modele_sentiment",
)
EXCEL_ROWS = 1_048_576


def safe_text(value: str) -> str:
    first = next(dropwhile(
        lambda char: char.isspace() or category(char) in {"Cc", "Cf"}, normalize("NFKC", value)
    ), "")
    if value.startswith(("\t", "\r", "\n")) or first in {"=", "+", "-", "@"}:
        return "'" + value
    return value


def cell(value):
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, str):
        return safe_text(value)
    return value


def export_query(organization_id, filters, features):
    columns = list(BASE_COLUMNS)
    query = select(
        Review.id, Review.text, Review.source, Review.published_at, Review.created_at,
        Brand.name, Store.name, Product.name, Review.status, Review.sentiment, Review.probability,
        Review.analyzed_at, Review.sentiment_model_version,
    ).select_from(Review)
    for model, reference in ((Brand, Review.brand_id), (Store, Review.store_id), (Product, Review.product_id)):
        query = query.outerjoin(model, (model.organization_id == Review.organization_id) & (model.id == reference))
    if "themes" in features:
        themes = select(func.string_agg(Theme.name, aggregate_order_by(literal(" | "), Theme.name))).select_from(
            ReviewTheme
        ).join(Theme, (Theme.organization_id == ReviewTheme.organization_id) & (Theme.id == ReviewTheme.theme_id)
        ).where(ReviewTheme.organization_id == organization_id, ReviewTheme.review_id == Review.id)
        query = query.add_columns(themes.scalar_subquery(), Review.themes_model_version)
        columns.extend(("themes", "modele_themes"))
    if "responses" in features:
        reply = select(func.coalesce(Response.edited_text, Response.proposed_text)).where(
            Response.organization_id == organization_id, Response.review_id == Review.id,
        ).order_by(Response.id.desc()).limit(1)
        query = query.add_columns(reply.scalar_subquery())
        columns.append("reponse_suggeree")
    return columns, query.where(*review_conditions(organization_id, filters)).order_by(Review.id)


def write_export(output, file_format, columns, rows):
    if file_format == "csv":
        output.write(b"\xef\xbb\xbf")
        buffer = StringIO(newline="")
        writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
        for values in _with_header(columns, rows):
            writer.writerow(values)
            output.write(buffer.getvalue().encode("utf-8"))
            buffer.seek(0)
            buffer.truncate()
    else:
        with Workbook(output, {
            "constant_memory": True, "tmpdir": str(Path.cwd()),
            "strings_to_formulas": False, "strings_to_urls": False, "use_zip64": True,
        }) as workbook:
            header = workbook.add_format({"bold": True, "bg_color": "#DDF2E8"})
            sheet = None
            for index, values in enumerate(rows):
                offset = index % (EXCEL_ROWS - 1)
                if offset == 0:
                    sheet = _sheet(workbook, columns, header, index // (EXCEL_ROWS - 1) + 1)
                sheet.write_row(offset + 1, 0, [cell(value) for value in values])
            if sheet is None:
                _sheet(workbook, columns, header, 1)


def _with_header(columns, rows):
    yield columns
    for values in rows:
        yield [cell(value) for value in values]


def _sheet(workbook, columns, header, number):
    sheet = workbook.add_worksheet(f"Avis {number}")
    sheet.freeze_panes(1, 0)
    sheet.set_column(0, len(columns) - 1, 20)
    sheet.set_column(1, 1, 60)
    sheet.write_row(0, 0, columns, header)
    return sheet
