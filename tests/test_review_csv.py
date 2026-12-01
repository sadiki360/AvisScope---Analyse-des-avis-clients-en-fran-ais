from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.reviews import MAX_CSV_BYTES, MAX_ROWS, ReviewInput
from app.services.review_csv import CsvError, parse_csv
from app.services.review_imports import fingerprint


def test_csv_utf8_bom_multiline_and_optional_columns():
    text = 'text,published_at\r\n"Très bien,\nmerci",2026-11-03T12:30:00+01:00\nInvalide,demain\n'
    rows, errors = parse_csv(text.encode("utf-8-sig"))
    assert rows[0][0] == 2
    assert rows[0][1].text == "Très bien,\nmerci"
    assert rows[0][1].published_at == datetime(2026, 11, 3, 11, 30, tzinfo=UTC)
    assert errors[0].row == 4 and "Date" in errors[0].message


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"title\na\n", "colonne text"), (b"text,text\na,b\n", "en-tête"),
        (b"text\n\xe9\n", "UTF-8"), (b'text\n"unfinished\n', "mal formé"),
        (b"text\n", "aucun avis"), (b"x" * (MAX_CSV_BYTES + 1), "1 Mio"),
        (b"text\n" + b"x\n" * (MAX_ROWS + 1), "plus de"),
    ],
)
def test_csv_rejects_invalid_files(content, message):
    with pytest.raises(CsvError, match=message):
        parse_csv(content)


def test_fingerprint_is_stable_and_respects_scope_of_identity():
    original = ReviewInput(text="Écran  clair", published_at="2026-11-23T10:00:00+01:00")
    duplicate = ReviewInput(text="E\u0301CRAN\nCLAIR", published_at="2026-11-23T09:00:00Z")
    assert fingerprint(original, 1, None, None) == fingerprint(duplicate, 1, None, None)
    assert fingerprint(original, 1, None, None) != fingerprint(duplicate, 2, None, None)
    assert fingerprint(ReviewInput(text="A", external_id=" é "), None, None, None) == fingerprint(
        ReviewInput(text="B", external_id="e\u0301"), 4, None, 6
    )


def test_validates_datetime_and_rejects_client_organization():
    for data in ({"published_at": "2026-11-01T17:00:00"}, {"organization_id": 99}):
        with pytest.raises(ValidationError):
            ReviewInput.model_validate({"text": "Avis", **data})
    assert ReviewInput(text="Avis", published_at="2026-11-01").published_at == datetime(
        2026, 11, 1, tzinfo=UTC
    )


def test_demo_file_contains_30_valid_techstore_rows():
    path = Path(__file__).resolve().parents[1] / "examples" / "avis_demo.csv"
    rows, errors = parse_csv(path.read_bytes())
    assert len(rows) == 30 and not errors
    assert len({row.external_id for _, row in rows}) == 30
    assert {(row.brand, row.store, row.product) for _, row in rows} == {
        ("TechStore Electronics", "Casablanca Centre", "Smartphone X1")
    }
