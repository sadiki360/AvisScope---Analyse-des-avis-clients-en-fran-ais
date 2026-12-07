from datetime import timedelta
from math import erfc, sqrt
import re

from sqlalchemy import func, select

from app.models import Alert, AlertRule, Review, ReviewAlert, Theme

DEFAULT_THRESHOLD = 0.75
DEFAULT_VOLUME = 20


def unread_alerts(db, organization_id: int) -> int:
    spikes = select(func.count()).select_from(Alert).where(
        Alert.organization_id == organization_id, Alert.status == "open",
    ).scalar_subquery()
    individual = select(func.count()).select_from(ReviewAlert).where(
        ReviewAlert.organization_id == organization_id, ReviewAlert.status == "open",
    ).scalar_subquery()
    return db.scalar(select(spikes + individual))


def rise_probability(current_negative, current_count, reference_negative, reference_count):
    """One-sided pooled two-proportion test, when expected cell counts permit it."""
    if not current_count or not reference_count:
        return None
    pooled = (current_negative + reference_negative) / (current_count + reference_count)
    if min(current_count, reference_count) * min(pooled, 1 - pooled) < 5:
        return None
    difference = current_negative / current_count - reference_negative / reference_count
    standard_error = sqrt(pooled * (1 - pooled) * (1 / current_count + 1 / reference_count))
    return erfc(difference / (sqrt(2) * standard_error)) / 2


def evaluate_alerts(db, review, theme_ids):
    """Called in the result transaction with the organization locked."""
    if review.sentiment != "negative":
        return
    org_id = review.organization_id
    rule = db.get(AlertRule, org_id)
    threshold = rule.threshold if rule else DEFAULT_THRESHOLD
    if (
        (rule is None or rule.enabled) and review.probability >= threshold
        and (rule is None or rule.theme_id is None or rule.theme_id in theme_ids)
        and not db.scalar(select(ReviewAlert.id).where(
            ReviewAlert.organization_id == org_id, ReviewAlert.review_id == review.id,
        ))
    ):
        reason = f"Prédiction négative à {review.probability:.1%} (seuil {threshold:.0%})"
        if rule and rule.theme_id is not None:
            theme = db.scalar(select(Theme.name).where(
                Theme.organization_id == org_id, Theme.id == rule.theme_id,
            ))
            reason += f" · Thème : {theme}"
        db.add(ReviewAlert(
            organization_id=org_id, review_id=review.id, reason=reason,
            priority="high" if review.probability >= 0.90 else "normal",
        ))
    if rule is None or rule.spikes_enabled:
        detect_spike(db, review, rule.minimum_volume if rule else DEFAULT_VOLUME)


def detect_spike(db, review, minimum_volume):
    end = review.analyzed_at
    start = end - timedelta(hours=24)
    reference_start = start - timedelta(days=7)
    day_start = end.replace(hour=0, minute=0, second=0, microsecond=0)
    if db.scalar(select(Alert.id).where(
        Alert.organization_id == review.organization_id, Alert.period_end >= day_start,
    ).limit(1)):
        return
    db.flush()
    recent = Review.analyzed_at >= start
    negative = Review.sentiment == "negative"
    current_count, current_negative, reference_count, reference_negative = db.execute(select(
        func.count().filter(recent), func.count().filter(recent, negative),
        func.count().filter(~recent), func.count().filter(~recent, negative),
    ).where(
        Review.organization_id == review.organization_id, Review.status == "completed",
        Review.sentiment.is_not(None), Review.analyzed_at.between(reference_start, end),
    )).one()
    if min(current_count, reference_count) < minimum_volume:
        return
    observed, baseline = current_negative / current_count, reference_negative / reference_count
    p_value = rise_probability(current_negative, current_count, reference_negative, reference_count)
    if observed - baseline >= 0.10 and p_value is not None and p_value <= 0.01:
        db.add(Alert(
            organization_id=review.organization_id, period_start=start, period_end=end,
            observed_rate=observed, baseline_rate=baseline, volume=current_count,
            p_value=p_value, significant=True,
        ))


REPLY_TOPICS = {
    "livraison": "les conditions de livraison",
    "prix": "le prix et la clarté des informations tarifaires",
    "qualité": "la qualité du produit ou de la prestation",
    "service": "la qualité de l’accompagnement",
}


def suggest_reply(review, themes, variant=0):
    context = (
        f" au sujet de {review.product.name}" if review.product else
        f" concernant le magasin {review.store.name}" if review.store else
        f" concernant {review.brand.name}" if review.brand else ""
    )
    topics = [REPLY_TOPICS[name] for name in REPLY_TOPICS if name in themes]
    details = " et ".join([", ".join(topics[:-1]), topics[-1]]) if len(topics) > 1 else next(iter(topics), "")
    # The source text guides tone or the invitation to follow up; it is never copied into a response.
    question = "?" in review.text
    brief = len(re.findall(r"\w+", review.text)) < 6
    intro = (f"Merci d’avoir pris le temps de partager votre avis{context}." if variant
             else f"Merci pour votre retour{context}.")
    if review.sentiment == "positive":
        message = "Nous sommes ravis que votre expérience vous ait plu." if not variant else "Votre retour positif nous fait plaisir."
        if details:
            message += f" Merci d’avoir partagé votre expérience concernant {details}."
        if question:
            message += " Si vous souhaitez échanger sur un point précis, vous pouvez contacter notre équipe en privé."
    else:
        message = ("Nous sommes désolés que votre expérience n’ait pas répondu à vos attentes." if not variant
                   else "Nous regrettons que votre expérience vous ait laissé cette impression.")
        if details:
            message += f" Nous prenons en compte votre retour sur {details}."
        if question or brief:
            message += " Si vous le souhaitez, contactez notre équipe en privé pour préciser votre demande."
        else:
            message += " Si vous le souhaitez, nous pouvons échanger en privé pour mieux comprendre la situation."
    return f"Bonjour,\n\n{intro} {message}\n\nBien cordialement,\nL’équipe"
