"""Connect the optional Compose worker to internal service names."""

from os import environ
from urllib.parse import quote

from sqlalchemy import URL

from worker.run import main


if __name__ == "__main__":
    environ["DATABASE_URL"] = URL.create(
        "postgresql+psycopg", username=environ["POSTGRES_USER"],
        password=environ["POSTGRES_PASSWORD"], host="postgres", database=environ["POSTGRES_DB"],
    ).render_as_string(hide_password=False)
    environ["REDIS_URL"] = "redis://:" + quote(environ["REDIS_PASSWORD"], safe="") + "@redis:6379/0"
    main()
