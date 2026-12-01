from datetime import UTC, datetime
from hashlib import sha256
from json import dumps
from typing import Literal
from unicodedata import normalize

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Brand, Product, Review, ReviewImport, Store
from app.schemas.reviews import ImportResult, ReviewInput, RowError
from app.services.access import lock_organization
from app.services.organizations import organization_query
from app.services.quotas import QuotaExceeded, reserve_monthly_reviews


def fingerprint(review: ReviewInput, brand_id, store_id, product_id) -> str:
    if review.external_id is not None:
        identity = ["external-v1", normalize("NFC", review.external_id)]
    else:
        text = normalize("NFC", " ".join(review.text.split()).casefold())
        date = review.published_at.isoformat() if review.published_at else None
        identity = ["content-v1", text, date, brand_id, store_id, product_id]
    return sha256(dumps(identity, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


class Catalog:
    def __init__(self, db: Session, organization_id: int, rows: list[tuple[int, ReviewInput]]):
        self.brands = {}
        self.stores = {}
        self.products = {}
        for model, field, lookup in (
            (Brand, "brand", self.brands), (Store, "store", self.stores),
            (Product, "product", self.products),
        ):
            names = {name for _, review in rows if (name := getattr(review, field)) is not None}
            if names:
                query = organization_query(model, organization_id).where(model.name.in_(names))
                for item in db.scalars(query):
                    key = item.name if model is Brand else (item.brand_id, item.name)
                    lookup.setdefault(key, []).append(item.id)

    @staticmethod
    def resolve(lookup, key, label):
        matches = lookup.get(key, [])
        if len(matches) != 1:
            raise ValueError(f"{label} introuvable." if not matches else f"{label} ambigu.")
        return matches[0]

    def resolve_review(self, review: ReviewInput) -> tuple[int | None, int | None, int | None]:
        if review.brand is None:
            if review.store is not None or review.product is not None:
                raise ValueError("Indiquez la marque du magasin ou du produit.")
            return None, None, None
        brand = self.resolve(self.brands, review.brand, "Marque")
        store = self.resolve(self.stores, (brand, review.store), "Magasin") if review.store else None
        product = self.resolve(self.products, (brand, review.product), "Produit") if review.product else None
        return brand, store, product


def import_reviews(
    db: Session,
    organization_id: int,
    source: Literal["csv", "api"],
    rows: list[tuple[int, ReviewInput]],
    errors: list[RowError] | None = None,
) -> ImportResult:
    """Enregistre avis, quota et historique dans la transaction de l’appelant."""
    lock_organization(db, organization_id)
    catalog = Catalog(db, organization_id, rows)
    errors = list(errors or [])
    candidates = {}
    duplicates = 0
    now = datetime.now(UTC)
    for line, review in rows:
        try:
            brand, store, product = catalog.resolve_review(review)
        except ValueError as error:
            errors.append(RowError(row=line, message=str(error)))
            continue
        digest = fingerprint(review, brand, store, product)
        if digest in candidates:
            duplicates += 1
            continue
        candidates[digest] = (line, {
            "organization_id": organization_id, "source": source, "text": review.text,
            "published_at": review.published_at or now, "brand_id": brand, "store_id": store,
            "product_id": product, "external_id": review.external_id, "fingerprint": digest,
        })

    ids = []
    if candidates:
        statement = insert(Review).values([values for _, values in candidates.values()])
        statement = statement.on_conflict_do_nothing(
            index_elements=[Review.organization_id, Review.fingerprint]
        ).returning(Review.id, Review.fingerprint)
        try:
            with db.begin_nested():
                inserted = dict((digest, review_id) for review_id, digest in db.execute(statement))
                duplicates += len(candidates) - len(inserted)
                if inserted:
                    reserve_monthly_reviews(db, organization_id, len(inserted))
                    ids = [inserted[digest] for digest in candidates if digest in inserted]
        except QuotaExceeded:
            errors.extend(
                RowError(row=candidates[digest][0], message="Quota mensuel insuffisant pour ce lot.")
                for digest in inserted
            )

    batch = ReviewImport(
        organization_id=organization_id, source=source, imported=len(ids),
        rejected=len(errors), duplicates=duplicates,
    )
    db.add(batch)
    db.flush()
    return ImportResult(
        import_id=batch.id, imported=batch.imported, rejected=batch.rejected,
        duplicates=batch.duplicates, review_ids=ids, errors=sorted(errors, key=lambda item: item.row),
    )
