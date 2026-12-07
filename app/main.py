from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from app.config import ConfigurationError
from app.routers import accounts, dashboard, integrations, intelligence, organizations, reviews
from app.routers.body_limits import CSV_PATH, ImportBodyLimit
from app.routers.web import HTML_HEADERS, templates

app = FastAPI(title="AvisScope")
app.add_middleware(ImportBodyLimit)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
app.include_router(accounts.router)
app.include_router(organizations.router)
app.include_router(dashboard.router)
app.include_router(integrations.router)
app.include_router(reviews.router)
app.include_router(reviews.api)
app.include_router(intelligence.router)


def web_error(request: Request, status: int, message: str) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request, name="error.html", context={"message": message, "status": status},
        status_code=status, headers=HTML_HEADERS,
    )


@app.exception_handler(HTTPException)
async def handle_http_error(request: Request, error: HTTPException):
    if request.url.path.startswith("/api/"):
        return await http_exception_handler(request, error)
    return web_error(request, error.status_code, error.detail)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, error: RequestValidationError):
    if request.url.path.startswith("/api/"):
        return await request_validation_exception_handler(request, error)
    if request.url.path == CSV_PATH:
        return web_error(request, 422, "Sélectionnez un fichier CSV à importer.")
    if request.url.path == "/organization/dashboard":
        return web_error(request, 422, "Vérifiez les dates et les filtres du tableau de bord.")
    return web_error(
        request, 422,
        "Vérifiez les champs saisis. À l’inscription, le mot de passe doit contenir de 12 à 128 caractères.",
    )


@app.exception_handler(ConfigurationError)
@app.exception_handler(OperationalError)
async def handle_unavailable(request: Request, error: Exception):
    message = "Ce service est temporairement indisponible."
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": message}, status_code=503)
    return web_error(request, 503, message)


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="index.html", headers=HTML_HEADERS)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
