from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy.orm import joinedload

from app.models import Brand, Membership, Product, Store, User
from app.routers.web import (
    DB, ActiveMembership, CurrentUser, ManagerWrite, ResourceId, check_csrf, page, redirect, writing,
)
from app.schemas.forms import CatalogForm, NamedForm
from app.services.access import membership_for
from app.services.organizations import organization_query
from app.services.plans import (
    FEATURE_LABELS, PLANS, can_manage_privileged_plan, create_brand, matches_privileged_email, queue_theme_backfill,
    require_feature, set_plan,
)

router = APIRouter(prefix="/organization")
csrf = [Depends(check_csrf)]
CatalogKind = Literal["brands", "stores", "products"]
CATALOG = {"brands": Brand, "stores": Store, "products": Product}
CATALOG_LABELS = {"brands": "Marques", "stores": "Magasins", "products": "Produits"}


@router.get("")
def organization(request: Request, actor: ActiveMembership, db: DB):
    groups = {}
    for kind, model in CATALOG.items():
        query = organization_query(model, actor.organization_id).order_by(model.name)
        if model is not Brand:
            query = query.options(joinedload(model.brand))
        groups[kind] = list(db.scalars(query))
    return page(
        request, "organization.html", actor=actor, groups=groups,
        labels=CATALOG_LABELS, plan=PLANS[actor.organization.plan],
    )


@router.get("/plan")
def plan(request: Request, actor: ActiveMembership, user: CurrentUser):
    privileged = can_manage_privileged_plan(user, actor)
    return page(
        request, "plan.html", actor=actor, plan=PLANS[actor.organization.plan],
        plans=PLANS, features=FEATURE_LABELS, privileged=privileged,
        incomplete_setup=not privileged and actor.role == "owner" and matches_privileged_email(user),
    )


def require_privileged_plan(user, actor, confirmed):
    if not can_manage_privileged_plan(user, actor):
        raise HTTPException(403, "Cette action est réservée au compte propriétaire autorisé.")
    if not confirmed:
        raise HTTPException(422, "Confirmez l’opération pour continuer.")


@router.post("/plan/change", dependencies=csrf)
def change_plan(
    actor: ManagerWrite, user: CurrentUser, db: DB, target: Annotated[Literal["free", "pro"], Form()],
    confirmed: Annotated[bool, Form()] = False,
):
    require_privileged_plan(user, actor, confirmed)
    with writing(db):
        set_plan(db, actor.organization_id, target)
    return redirect("/organization/plan")


@router.post("/plan/reanalyze", dependencies=csrf)
def reanalyze_for_pro(
    actor: ManagerWrite, user: CurrentUser, db: DB, confirmed: Annotated[bool, Form()] = False,
):
    require_privileged_plan(user, actor, confirmed)
    require_feature(actor.organization.plan, "themes")
    with writing(db):
        queue_theme_backfill(db, actor.organization_id)
    return redirect("/organization/reviews")


@router.get("/members")
def members(request: Request, actor: ActiveMembership, db: DB):
    query = (
        organization_query(Membership, actor.organization_id)
        .add_columns(User.name, User.email).join(Membership.user).order_by(User.name)
    )
    return page(request, "members.html", actor=actor, members=db.execute(query).all())


@router.post("/members/{user_id}/role", dependencies=csrf)
def change_role(
    user_id: ResourceId, role: Annotated[Literal["admin", "member"], Form()],
    actor: ManagerWrite, db: DB,
):
    if actor.role != "owner":
        raise HTTPException(403, "Seul le propriétaire peut modifier les rôles.")
    with writing(db):
        target = membership_for(db, user_id, actor.organization_id)
        if target.role == "owner":
            raise HTTPException(403, "Le rôle de propriétaire ne peut pas être modifié.")
        target.role = role
    return redirect("/organization/members")


@router.post("/members/{user_id}/remove", dependencies=csrf)
def remove_member(user_id: ResourceId, actor: ManagerWrite, db: DB):
    with writing(db, "Ce membre est référencé dans l’historique des validations."):
        target = membership_for(db, user_id, actor.organization_id)
        if target.role == "owner" or (actor.role == "admin" and target.role == "admin"):
            raise HTTPException(403, "Vous ne pouvez pas retirer ce membre.")
        db.delete(target)
    return redirect("/organization/members")


def catalog_item(db: DB, kind: CatalogKind, item_id: int, organization_id: int):
    model = CATALOG[kind]
    item = db.scalar(organization_query(model, organization_id).where(model.id == item_id))
    if item is None:
        raise HTTPException(404, "Élément introuvable dans cette organisation.")
    return item


@router.post("/catalog/{kind}", dependencies=csrf)
def add_catalog_item(
    kind: CatalogKind, actor: ManagerWrite, db: DB,
    data: Annotated[CatalogForm, Form()],
):
    with writing(db, "Un élément portant ce nom existe déjà."):
        if kind == "brands":
            create_brand(db, actor.organization, data.name)
        else:
            if data.brand_id is None:
                raise HTTPException(422, "Sélectionnez une marque.")
            catalog_item(db, "brands", data.brand_id, actor.organization_id)
            db.add(CATALOG[kind](
                name=data.name, brand_id=data.brand_id, organization_id=actor.organization_id
            ))
    return redirect("/organization")


@router.post("/catalog/{kind}/{item_id}/edit", dependencies=csrf)
def edit_catalog_item(
    kind: CatalogKind, item_id: ResourceId, data: Annotated[NamedForm, Form()],
    actor: ManagerWrite, db: DB,
):
    with writing(db, "Un élément portant ce nom existe déjà."):
        catalog_item(db, kind, item_id, actor.organization_id).name = data.name
    return redirect("/organization")


@router.post("/catalog/{kind}/{item_id}/remove", dependencies=csrf)
def remove_catalog_item(kind: CatalogKind, item_id: ResourceId, actor: ManagerWrite, db: DB):
    with writing(db, "Cet élément est référencé par d’autres données de l’organisation."):
        db.delete(catalog_item(db, kind, item_id, actor.organization_id))
    return redirect("/organization")
