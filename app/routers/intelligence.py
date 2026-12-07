from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.models import Alert, AlertRule, Response, Review, ReviewAlert, ReviewTheme, Theme
from app.routers.web import (
    DB, ActiveMembership, ManagerWrite, ResourceId, check_csrf, page, redirect, writing,
)
from app.services.intelligence import DEFAULT_THRESHOLD, DEFAULT_VOLUME, suggest_reply
from app.services.organizations import organization_query
from app.services.plans import require_feature

router = APIRouter(prefix="/organization", include_in_schema=False)
csrf_required = [Depends(check_csrf)]
AlertCursor = Annotated[int | None, Query(gt=0, le=2**63 - 1)]
ALERT_PAGE_SIZE = 50


def alert_page(db, query, model, before):
    if before is not None:
        query = query.where(model.id < before)
    rows = list(db.scalars(query.order_by(model.id.desc()).limit(ALERT_PAGE_SIZE + 1)))
    return rows[:ALERT_PAGE_SIZE], rows[ALERT_PAGE_SIZE - 1].id if len(rows) > ALERT_PAGE_SIZE else None


@router.get("/alerts")
def alerts(
    request: Request, actor: ActiveMembership, db: DB,
    before_review: AlertCursor = None, before_spike: AlertCursor = None,
):
    require_feature(actor.organization.plan, "alerts")
    org_id = actor.organization_id
    individual, next_review = alert_page(
        db, organization_query(ReviewAlert, org_id).options(joinedload(ReviewAlert.review)), ReviewAlert, before_review,
    )
    spikes, next_spike = alert_page(db, organization_query(Alert, org_id), Alert, before_spike)
    review_cursor = {"before_review": before_review} if before_review else {}
    spike_cursor = {"before_spike": before_spike} if before_spike else {}
    return page(
        request, "alerts.html", actor=actor, individual=individual, spikes=spikes,
        rule=db.get(AlertRule, org_id), themes=db.scalars(organization_query(Theme, org_id).order_by(Theme.name)),
        default_threshold=DEFAULT_THRESHOLD, default_volume=DEFAULT_VOLUME,
        next_review="?" + urlencode(spike_cursor | {"before_review": next_review}) if next_review else None,
        next_spike="?" + urlencode(review_cursor | {"before_spike": next_spike}) if next_spike else None,
    )


@router.post("/alerts/rule", dependencies=csrf_required)
def configure_rule(
    actor: ManagerWrite, db: DB, threshold: Annotated[float, Form(ge=0, le=100)],
    theme: Annotated[int, Form(ge=0, le=2**63 - 1)],
    minimum_volume: Annotated[int, Form(ge=10, le=50_000)],
    enabled: Annotated[bool, Form()] = False, spikes_enabled: Annotated[bool, Form()] = False,
):
    require_feature(actor.organization.plan, "alerts")
    org_id = actor.organization_id
    if theme and not db.scalar(organization_query(Theme, org_id).where(Theme.id == theme)):
        raise HTTPException(404, "Thème introuvable.")
    with writing(db):
        rule = db.get(AlertRule, org_id) or AlertRule(organization_id=org_id)
        rule.threshold = threshold / 100
        rule.theme_id = theme or None
        rule.minimum_volume = minimum_volume
        rule.enabled = enabled
        rule.spikes_enabled = spikes_enabled
        db.add(rule)
    return redirect("/organization/alerts")


@router.post("/alerts/{kind}/{alert_id}", dependencies=csrf_required)
def update_alert(
    kind: Literal["review", "spike"], alert_id: ResourceId, actor: ManagerWrite, db: DB,
    status: Annotated[Literal["acknowledged", "closed"], Form()],
):
    require_feature(actor.organization.plan, "alerts")
    model = ReviewAlert if kind == "review" else Alert
    with writing(db):
        alert = db.scalar(organization_query(model, actor.organization_id).where(model.id == alert_id))
        if alert is None:
            raise HTTPException(404, "Alerte introuvable.")
        if alert.status != "closed":
            alert.status = status
    return redirect("/organization/alerts")


def reply_review(db, actor, review_id):
    require_feature(actor.organization.plan, "responses")
    review = db.scalar(organization_query(Review, actor.organization_id).where(Review.id == review_id))
    if review is None:
        raise HTTPException(404, "Avis introuvable.")
    if review.status != "completed" or review.sentiment is None:
        raise HTTPException(409, "Attendez la fin de l’analyse avant de proposer une réponse.")
    return review


def current_draft(db, review):
    return db.scalar(organization_query(Response, review.organization_id).where(
        Response.review_id == review.id, Response.status == "draft",
    ).order_by(Response.id.desc()).limit(1))


@router.get("/reviews/{review_id}/reply")
def reply(request: Request, review_id: ResourceId, actor: ActiveMembership, db: DB):
    review = reply_review(db, actor, review_id)
    return page(request, "reply.html", actor=actor, review=review, draft=current_draft(db, review))


@router.post("/reviews/{review_id}/reply", dependencies=csrf_required)
def write_reply(
    review_id: ResourceId, actor: ManagerWrite, db: DB,
    action: Annotated[Literal["generate", "save"], Form()],
    edited: Annotated[str, Form(max_length=5000)] = "",
):
    with writing(db):
        review = reply_review(db, actor, review_id)
        draft = current_draft(db, review)
        if action == "generate":
            themes = list(db.scalars(select(Theme.name).join(
                ReviewTheme, (ReviewTheme.organization_id == Theme.organization_id) & (ReviewTheme.theme_id == Theme.id),
            ).where(ReviewTheme.organization_id == review.organization_id, ReviewTheme.review_id == review_id)))
            standard = suggest_reply(review, themes)
            proposed = suggest_reply(review, themes, 1) if draft and draft.proposed_text == standard else standard
            if draft:
                draft.proposed_text = proposed
            else:
                db.add(Response(organization_id=review.organization_id, review_id=review_id, proposed_text=proposed))
        else:
            if draft is None or not edited.strip():
                raise HTTPException(422, "Générez une suggestion et saisissez une réponse.")
            draft.edited_text = edited.strip()
    return redirect(f"/organization/reviews/{review_id}/reply")
