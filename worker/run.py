from argparse import ArgumentParser
from datetime import UTC, datetime
from os import environ, name
from time import sleep

from redis.exceptions import RedisError
from rq import Queue, SimpleWorker, Worker
from sqlalchemy.exc import OperationalError
from sqlalchemy import func, select, update

from app.database import get_session_factory
from app.models import Review
from worker.analysis import ML_ANALYZER
from worker.queue import dispatch_pending, review_queue


def build_worker(queue: Queue):
    worker_class = SimpleWorker if name == "nt" else Worker
    return worker_class([queue], connection=queue.connection, serializer=queue.serializer)


def main() -> None:
    parser = ArgumentParser(description="File d’analyse des avis.")
    parser.add_argument("mode", choices=("dispatch", "work", "retry", "verify-models"))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--organization-id", type=int)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.mode == "retry":
        if not args.organization_id or not 0 < args.organization_id < 2**63:
            parser.error("--organization-id est obligatoire pour retry")
        now = datetime.now(UTC)
        conditions = (Review.organization_id == args.organization_id, Review.status.in_(("pending", "failed")))
        with get_session_factory().begin() as db:
            if args.apply:
                count = db.execute(update(Review).where(*conditions).values(
                    status="pending", analysis_attempts=0, analysis_epoch=Review.analysis_epoch + 1,
                    analysis_error=None, analysis_next_at=now,
                )).rowcount
            else:
                count = db.scalar(select(func.count()).select_from(Review).where(*conditions))
        print(f"Avis concernés : {count}" + ("" if args.apply else " (simulation)"))
        return
    if args.mode == "verify-models" or (
        args.mode == "work" and environ.get("REVIEW_ANALYZER", "").strip() == ML_ANALYZER
    ):
        from worker.ml_analyzer import configured_model

        for kind in ("sentiment", "themes"):
            try:
                configured_model(kind)
            except Exception as error:
                message = f"Modèle {kind} indisponible ({type(error).__name__}). Vérifiez le chemin, le manifeste et le runtime."
                if kind == "sentiment" or args.mode == "verify-models":
                    parser.exit(1, message + "\n")
                print(message, flush=True)
        if args.mode == "verify-models":
            print("Modèles locaux vérifiés.")
            return
    queue = review_queue()
    if args.mode == "work":
        build_worker(queue).work(burst=args.once)
        return

    while True:
        try:
            count = dispatch_pending(queue)
            if count or args.once:
                print(f"Taches transmises : {count}", flush=True)
        except (RedisError, OperationalError):
            if args.once:
                parser.exit(1, "Redis ou PostgreSQL indisponible.\n")
            print("Redis ou PostgreSQL indisponible. Nouvelle tentative dans 5 secondes.", flush=True)
        if args.once:
            break
        sleep(5)


if __name__ == "__main__":
    main()
