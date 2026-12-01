import csv
from io import StringIO

from pydantic import ValidationError

from app.schemas.reviews import CSV_COLUMNS, MAX_CSV_BYTES, MAX_ROWS, ReviewInput, RowError

CSV_TEMPLATE = ",".join(CSV_COLUMNS) + "\r\n"
FIELD_LABELS = {
    "text": "Texte", "published_at": "Date de publication", "brand": "Marque",
    "store": "Magasin", "product": "Produit", "external_id": "Identifiant externe",
}


class CsvError(ValueError):
    """Le fichier entier doit être corrigé avant l’import."""


def field_error(error: dict) -> str:
    field = FIELD_LABELS[error["loc"][0]]
    messages = {
        "missing": "champ obligatoire",
        "string_too_short": "champ vide",
        "string_too_long": "champ trop long",
        "value_error": str(error.get("ctx", {}).get("error", "valeur invalide")),
    }
    return f"{field} · {messages.get(error['type'], 'valeur invalide')}"


def parse_csv(content: bytes) -> tuple[list[tuple[int, ReviewInput]], list[RowError]]:
    if len(content) > MAX_CSV_BYTES:
        raise CsvError("Le fichier dépasse 1 Mio.")
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise CsvError("Enregistrez le fichier au format UTF-8 ou UTF-8 avec BOM.") from error

    reader = csv.reader(StringIO(decoded, newline=""), strict=True)
    valid = []
    errors = []
    try:
        headers = [name.strip() for name in next(reader, [])]
        if "text" not in headers or len(headers) != len(set(headers)) or set(headers) - set(CSV_COLUMNS):
            raise CsvError("Vérifiez l’en-tête du CSV, séparé par des virgules. La colonne text est obligatoire.")
        row_count = 0
        while True:
            line = reader.line_num + 1
            fields = next(reader, None)
            if fields is None:
                break
            if not fields:
                continue
            row_count += 1
            if row_count > MAX_ROWS:
                raise CsvError(f"Le fichier contient plus de {MAX_ROWS} avis.")
            if len(fields) != len(headers):
                errors.append(RowError(row=line, message="Nombre de colonnes incorrect."))
                continue
            data = {
                name: value if name == "text" else value.strip() or None
                for name, value in zip(headers, fields)
            }
            try:
                valid.append((line, ReviewInput.model_validate(data)))
            except ValidationError as error:
                messages = (field_error(item) for item in error.errors())
                errors.append(RowError(row=line, message=" / ".join(messages)))
    except csv.Error as error:
        raise CsvError(f"CSV mal formé près de la ligne {reader.line_num}. Vérifiez les guillemets.") from error
    if not valid and not errors:
        raise CsvError("Le fichier ne contient aucun avis.")
    return valid, errors
