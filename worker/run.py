from argparse import ArgumentParser
from os import name
from time import sleep

from redis.exceptions import RedisError
from rq import Queue, SimpleWorker, Worker
from sqlalchemy.exc import OperationalError

from worker.queue import dispatch_pending, review_queue


def build_worker(queue: Queue):
    worker_class = SimpleWorker if name == "nt" else Worker
    return worker_class([queue], connection=queue.connection, serializer=queue.serializer)


def main() -> None:
    parser = ArgumentParser(description="File d’analyse des avis.")
    parser.add_argument("mode", choices=("dispatch", "work"))
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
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
