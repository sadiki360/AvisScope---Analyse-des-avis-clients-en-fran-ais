from contextlib import contextmanager
from pathlib import Path
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Path as PathParameter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Membership, User
from app.services.access import MANAGERS, ROLE_LABELS, lock_organization, membership_for, require_role
from app.services.security import (
    SESSION_SECONDS, BrowserSession, decode_session, development_mode, new_credential,
)

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))
templates.env.globals.update(role_labels=ROLE_LABELS, manager_roles=MANAGERS)
DB = Annotated[Session, Depends(get_db)]
ResourceId = Annotated[int, PathParameter(gt=0, le=2**63 - 1)]
HTML_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; "
        "script-src 'self'; img-src 'self' data:; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    ),
}


def cookie_name(name: str) -> str:
    return name if development_mode() else f"__Host-{name}"


def cookie_options() -> dict:
    return {"httponly": True, "secure": not development_mode(), "samesite": "lax", "path": "/"}


def session_cookie(request: Request) -> BrowserSession | None:
    token = request.cookies.get(cookie_name("avisscope_session"))
    return decode_session(token) if token else None


def require_session(request: Request) -> BrowserSession:
    session = session_cookie(request)
    if session is None:
        raise HTTPException(401, "Connectez-vous pour accéder à cet espace.")
    return session


SessionClaims = Annotated[BrowserSession, Depends(require_session)]


def current_user(session: SessionClaims, db: DB) -> User:
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(401, "Cette session n’est plus valide.")
    return user


def active_membership(
    request: Request,
    session: SessionClaims,
    user: Annotated[User, Depends(current_user)],
    db: DB,
) -> Membership:
    if session.organization_id is None:
        raise HTTPException(403, "Sélectionnez une organisation dans votre espace personnel.")
    membership = membership_for(db, user.id, session.organization_id)
    if request.method == "GET" and membership.organization.plan == "pro":
        from app.services.intelligence import unread_alerts

        request.state.unread_alerts = unread_alerts(db, membership.organization_id)
    return membership


def manager(membership: Annotated[Membership, Depends(active_membership)]) -> Membership:
    require_role(membership, MANAGERS)
    return membership


CurrentUser = Annotated[User, Depends(current_user)]
ActiveMembership = Annotated[Membership, Depends(active_membership)]
Manager = Annotated[Membership, Depends(manager)]


def manager_write(actor: Manager, db: DB) -> Membership:
    lock_organization(db, actor.organization_id)
    actor = membership_for(db, actor.user_id, actor.organization_id)
    require_role(actor, MANAGERS)
    return actor


ManagerWrite = Annotated[Membership, Depends(manager_write)]


@contextmanager
def writing(db: Session, conflict: str = "Cette opération est en conflit avec les données existantes."):
    try:
        yield
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, conflict) from error
    except Exception:
        db.rollback()
        raise


async def check_csrf(request: Request) -> None:
    csrf = (await request.form()).get("csrf")
    session = session_cookie(request)
    expected = session.csrf if session else request.cookies.get(cookie_name("avisscope_csrf"))
    if not expected or not isinstance(csrf, str) or not compare_digest(expected.encode(), csrf.encode()):
        raise HTTPException(403, "La vérification de sécurité a échoué. Rechargez le formulaire.")


def page(request: Request, template: str, *, status_code: int = 200, **context) -> HTMLResponse:
    session = session_cookie(request)
    csrf = session.csrf if session else request.cookies.get(cookie_name("avisscope_csrf"))
    needs_cookie = csrf is None
    csrf = csrf or new_credential()
    response = templates.TemplateResponse(
        request=request, name=template,
        context={"csrf": csrf, "signed_in": session is not None, **context},
        status_code=status_code, headers=HTML_HEADERS,
    )
    if needs_cookie:
        response.set_cookie(
            cookie_name("avisscope_csrf"), csrf, max_age=SESSION_SECONDS, **cookie_options()
        )
    return response


def redirect(location: str, token: str | None = None) -> RedirectResponse:
    response = RedirectResponse(location, status_code=303, headers={"Cache-Control": "no-store"})
    if token:
        response.set_cookie(
            cookie_name("avisscope_session"), token, max_age=SESSION_SECONDS, **cookie_options()
        )
        response.delete_cookie(cookie_name("avisscope_csrf"), **cookie_options())
    return response
