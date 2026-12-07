import csv
from datetime import UTC, datetime
from io import BytesIO, StringIO
import os
from xml.etree import ElementTree
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.main import app
from app.models import Brand, Organization, Response, ReviewTheme, Theme
from app.services.review_exports import safe_text, write_export
from test_integration import identity, postgres, review_for, signup

EXPORT = "/organization/reviews/export/"
NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def read_csv(content):
    assert content.startswith(b"\xef\xbb\xbf")
    return list(csv.DictReader(StringIO(content.decode("utf-8-sig"), newline=""), delimiter=";"))


def read_xlsx(content):
    with ZipFile(BytesIO(content)) as archive:
        root = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    assert root.find(".//x:f", NS) is None
    assert root.find(".//x:hyperlink", NS) is None
    return root


@pytest.mark.parametrize("value", ["=1+1", "+1", "-1", "@SUM(1)", "\u200e\t ＝1", "\nvaleur"])
def test_formula_like_strings_are_neutralized(value):
    assert safe_text(value) == "'" + value


def test_formats_protect_cells_and_preserve_text_and_numbers():
    row = ("Écran ; élégant\nTrès bon", '=HYPERLINK("https://example.invalid")', 0.75, None)
    header = ("texte", "réponse", "probabilité", "marque")
    csv_file = BytesIO()
    write_export(csv_file, "csv", header, [row])
    assert list(read_csv(csv_file.getvalue())[0].values()) == [row[0], "'" + row[1], "0.75", ""]
    xlsx = BytesIO()
    write_export(xlsx, "xlsx", header, [row])
    sheet = read_xlsx(xlsx.getvalue())
    assert sheet.find(".//x:c[@r='B2']/x:is/x:t", NS).text == "'" + row[1]
    assert sheet.find(".//x:c[@r='C2']/x:v", NS).text == "0.75"
    assert sheet.find(".//x:c[@r='D2']", NS) is None


def test_export_requires_authentication():
    with TestClient(app) as client:
        assert client.get(EXPORT + "csv").status_code == 401


@pytest.mark.skipif(os.getenv("AVISSCOPE_RUN_INTEGRATION") != "1", reason="PostgreSQL isolé requis.")
def test_real_exports_scope_filters_columns_and_missing_values(postgres):
    with TestClient(app, follow_redirects=False) as pro, TestClient(app, follow_redirects=False) as free:
        pro_email = signup(pro, "Export Pro")
        free_email = signup(free, "Export Gratuit")
        now = datetime.now(UTC)
        with postgres.begin() as db:
            _, pro_id = identity(db, pro_email)
            _, free_id = identity(db, free_email)
            db.get(Organization, pro_id).plan = "pro"
            brand = Brand(organization_id=free_id, name="Marque privée")
            db.add(brand)
            db.flush()
            foreign_brand = brand.id
            first = review_for(pro_id, "1" * 64, status="completed", sentiment="negative", probability=.85)
            first.source = "csv"
            first.text = "Écran ; abîmé\nService décevant"
            first.analyzed_at = now
            first.sentiment_model_version = "combined@123"
            first.themes_model_version = "themes@456"
            second = review_for(pro_id, "2" * 64)
            second.source = "api"
            other = review_for(free_id, "3" * 64, brand_id=foreign_brand)
            other.source = "csv"
            other.text = "Avis confidentiel"
            db.add_all([first, second, other])
            db.flush()
            theme_id = db.scalar(select(Theme.id).where(Theme.organization_id == pro_id, Theme.name == "qualité"))
            db.add_all([
                ReviewTheme(organization_id=pro_id, review_id=first.id, theme_id=theme_id),
                Response(organization_id=pro_id, review_id=first.id, proposed_text="Bonjour", edited_text="=1+1"),
                Response(organization_id=free_id, review_id=other.id, proposed_text="Confidentiel"),
            ])
            exported_id = first.id
        response = pro.get(EXPORT + "csv", params={"source": "csv", "theme_id": theme_id})
        assert response.status_code == 200 and "avisscope-avis-" in response.headers["content-disposition"]
        assert response.headers["cache-control"] == "no-store"
        row, = read_csv(response.content)
        assert row["id"] == str(exported_id) and row["texte"] == "Écran ; abîmé\nService décevant"
        assert row["sentiment"] == "negative" and row["probabilite"] == "0.85"
        assert row["analyse_utc"] == now.isoformat() and row["importation_utc"]
        assert row["marque"] == "" and row["themes"] == "qualité" and row["modele_themes"] == "themes@456"
        assert row["reponse_suggeree"] == "'=1+1"
        assert len(read_csv(pro.get(EXPORT + "csv").content)) == 2
        assert len(read_csv(pro.get(EXPORT + "csv", params={"q": "abîmé"}).content)) == 1
        assert not read_csv(pro.get(EXPORT + "csv", params={"q": "confidentiel"}).content)
        assert pro.get(EXPORT + "csv", params={"brand_id": foreign_brand}).status_code == 404
        assert free.get(EXPORT + "csv", params={"theme_id": theme_id}).status_code == 404
        free_row, = read_csv(free.get(EXPORT + "csv").content)
        assert free_row["texte"] == "Avis confidentiel" and free_row["sentiment"] == ""
        assert {"themes", "modele_themes", "reponse_suggeree"}.isdisjoint(free_row)
        sheet = read_xlsx(pro.get(EXPORT + "xlsx", params={"theme_id": theme_id}).content)
        assert len(sheet.findall(".//x:row", NS)) == 2
        assert sheet.find(".//x:c[@r='K2']/x:v", NS).text == "0.85"
        empty = read_xlsx(pro.get(EXPORT + "xlsx", params={"status": "failed"}).content)
        assert len(empty.findall(".//x:row", NS)) == 1
