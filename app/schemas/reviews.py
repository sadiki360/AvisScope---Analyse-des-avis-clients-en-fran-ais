from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

MAX_ROWS = 1_000
MAX_CSV_BYTES = 1_048_576
CSV_COLUMNS = ("text", "published_at", "brand", "store", "product", "external_id")
ReviewStatus = Literal["pending", "processing", "completed", "failed"]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
ExternalId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def parse_publication_date(value):
    if isinstance(value, str):
        try:
            normalized = value.strip()
            value = datetime.fromisoformat(normalized)
            if normalized == value.date().isoformat():
                value = value.replace(tzinfo=UTC)
        except (ValueError, OverflowError) as error:
            raise ValueError("Utilisez une date ISO ou un horodatage ISO avec fuseau.") from error
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Indiquez le fuseau horaire, par exemple Z ou +01:00.")
    try:
        return value.astimezone(UTC)
    except OverflowError as error:
        raise ValueError("La date est hors limites.") from error


def valid_text(value):
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("Ce champ contient un caractère nul.")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("Ce champ contient un caractère Unicode invalide.") from error
    return value


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000),
                    BeforeValidator(valid_text)]
    published_at: Annotated[datetime, BeforeValidator(parse_publication_date)] | None = None
    brand: Annotated[Label, BeforeValidator(valid_text)] | None = None
    store: Annotated[Label, BeforeValidator(valid_text)] | None = None
    product: Annotated[Label, BeforeValidator(valid_text)] | None = None
    external_id: Annotated[ExternalId, BeforeValidator(valid_text)] | None = None


class ReviewBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviews: list[ReviewInput] = Field(min_length=1, max_length=MAX_ROWS)


class RowError(BaseModel):
    row: int
    message: str


class ImportResult(BaseModel):
    import_id: int
    imported: int
    rejected: int
    duplicates: int
    review_ids: list[int]
    errors: list[RowError]


class ReviewState(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    external_id: str | None
    status: ReviewStatus
    sentiment: Literal["positive", "negative"] | None
    probability: float | None
    analysis_error: str | None
