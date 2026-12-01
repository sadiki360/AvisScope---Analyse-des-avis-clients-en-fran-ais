from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request

from app.routers.web import (
    DB, CurrentUser, SessionClaims, check_csrf, cookie_name, cookie_options, page, redirect, writing,
)
from app.schemas.forms import Credentials, Registration
from app.services.access import membership_for, user_memberships
from app.services.accounts import authenticate_account, register_account
from app.services.security import issue_session, jwt_secret

router = APIRouter()
csrf = [Depends(check_csrf)]


@router.get("/register")
def registration_page(request: Request):
    return page(request, "auth.html", registration=True)


@router.post("/register", dependencies=csrf)
def register(data: Annotated[Registration, Form()], db: DB):
    jwt_secret()
    with writing(db, "Cette adresse e-mail est déjà utilisée."):
        membership = register_account(db, data.name, data.email, data.password, data.company)
        token = issue_session(membership.user_id, membership.organization_id)
    return redirect("/organization/dashboard", token)


@router.get("/login")
def login_page(request: Request):
    return page(request, "auth.html", registration=False)


@router.post("/login", dependencies=csrf)
def login(data: Annotated[Credentials, Form()], db: DB):
    user = authenticate_account(db, data.email, data.password)
    memberships = user_memberships(db, user.id)
    organization_id = memberships[0].organization_id if len(memberships) == 1 else None
    destination = "/organization/dashboard" if organization_id is not None else "/account"
    return redirect(destination, issue_session(user.id, organization_id))


@router.post("/logout", dependencies=csrf)
def logout():
    response = redirect("/")
    for name in ("avisscope_session", "avisscope_csrf"):
        response.delete_cookie(cookie_name(name), **cookie_options())
    return response


@router.get("/account")
def account(request: Request, user: CurrentUser, session: SessionClaims, db: DB):
    memberships = user_memberships(db, user.id)
    actor = next((item for item in memberships if item.organization_id == session.organization_id), None)
    return page(
        request, "account.html", user=user, memberships=memberships, actor=actor,
        organization_id=session.organization_id,
    )


@router.post("/account/organization", dependencies=csrf)
def select_organization(
    organization_id: Annotated[int, Form(gt=0, le=2**63 - 1)], user: CurrentUser, db: DB
):
    membership_for(db, user.id, organization_id)
    return redirect("/organization/dashboard", issue_session(user.id, organization_id))
