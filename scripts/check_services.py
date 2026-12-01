from os import environ

from redis import Redis
from sqlalchemy import inspect, text

from app import models
from app.database import get_engine


def main() -> None:
    engine = get_engine()
    with engine.connect() as connection:
        database = connection.scalar(text("SELECT current_database()"))
        version = connection.scalar(text("SHOW server_version"))
        revisions = list(connection.scalars(text("SELECT version_num FROM alembic_version")))
        tables = set(inspect(connection).get_table_names())
        missing = {*models.Base.metadata.tables, "alembic_version"} - tables
        if missing:
            raise SystemExit(f"Tables manquantes ({', '.join(sorted(missing))})")

    with Redis.from_url(environ["REDIS_URL"], socket_connect_timeout=5, socket_timeout=5) as client:
        if not client.ping():
            raise SystemExit("Redis n’a pas répondu au ping.")

    print(f"PostgreSQL {version} | base {database} | Alembic {', '.join(revisions)}")
    print(f"Tables ({len(tables)}) : {', '.join(sorted(tables))}")
    print("Redis | PONG (AUTH OK)")


if __name__ == "__main__":
    main()
