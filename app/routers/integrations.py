from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.models import ApiKey
from app.routers.web import (
    DB, CurrentUser, Manager, ManagerWrite, ResourceId, check_csrf, page, redirect, writing,
)
from app.schemas.forms import InvitationForm, NamedForm
from app.services.integrations import (
    accept_invitation, authenticate_api_key, create_api_key, create_invitation, revoke_api_key,
)
from app.services.mail import InvitationMailer
from app.services.organizations import organization_query
from app.services.security import issue_session

router = APIRouter()
csrf = [Depends(check_csrf)]
bearer = HTTPBearer(auto_error=False)


@router.post("/organization/invitations", dependencies=csrf)
def invite(request: Request, data: Annotated[InvitationForm, Form()], actor: ManagerWrite, db: DB):
    if actor.role != "owner" and data.role != "member":
        raise HTTPException(403, "Seul le propriétaire peut inviter un administrateur.")
    try:
        mailer = InvitationMailer.from_environment()
    except ValueError as error:
        raise HTTPException(503, str(error)) from error
    with writing(db):
        token = create_invitation(db, actor.organization_id, data.email, data.role)
    try:
        link = mailer.deliver(data.email, token)
    except (OSError, ValueError) as error:
        raise HTTPException(502, "Invitation enregistrée. Le service SMTP n’a pas confirmé l’envoi.") from error
    return page(request, "delivery.html", actor=actor, link=link)


@router.get("/invitations/accept")
def invitation_page(request: Request, user: CurrentUser):
    return page(request, "invitation.html", user=user)


@router.post("/invitations/accept", dependencies=csrf)
def accept(token: Annotated[str, Form(min_length=43, max_length=43)], user: CurrentUser, db: DB):
    with writing(db):
        organization_id = accept_invitation(db, token, user)
        session = issue_session(user.id, organization_id)
    return redirect("/organization", session)


@router.get("/organization/api-keys")
def keys(request: Request, actor: Manager, db: DB):
    query = organization_query(ApiKey, actor.organization_id).order_by(ApiKey.created_at.desc())
    return page(request, "keys.html", actor=actor, keys=list(db.scalars(query)))


@router.post("/organization/api-keys", dependencies=csrf)
def add_key(request: Request, data: Annotated[NamedForm, Form()], actor: ManagerWrite, db: DB):
    with writing(db):
        secret = create_api_key(db, actor.organization_id, data.name)
    return page(request, "key_created.html", actor=actor, secret=secret, status_code=201)


@router.post("/organization/api-keys/{key_id}/revoke", dependencies=csrf)
def revoke_key(key_id: ResourceId, actor: ManagerWrite, db: DB):
    with writing(db):
        revoke_api_key(db, actor.organization_id, key_id)
    return redirect("/organization/api-keys")


def require_bearer(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is None:
        raise HTTPException(401, "Authentification requise.", headers={"WWW-Authenticate": "Bearer"})
    return credentials.credentials


def external_key(value: Annotated[str, Depends(require_bearer)], db: DB) -> ApiKey:
    return authenticate_api_key(db, value)


@router.get("/api/v1/identity")
def integration_identity(response: Response, key: Annotated[ApiKey, Depends(external_key)], db: DB):
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"organization_id": key.organization_id, "key_id": key.id}
