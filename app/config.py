from os import environ

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


class ConfigurationError(RuntimeError):
    """Une configuration requise est absente ou invalide."""


def get_database_url() -> URL:
    value = environ.get("DATABASE_URL", "").strip()
    if not value:
        raise ConfigurationError("Définissez DATABASE_URL pour accéder à PostgreSQL.")

    try:
        url = make_url(value)
    except (ArgumentError, ValueError) as error:
        raise ConfigurationError("Le format de DATABASE_URL est invalide.") from error
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise ConfigurationError("DATABASE_URL doit cibler PostgreSQL avec psycopg.")
    return url
