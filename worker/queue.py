from datetime import UTC, datetime
from os import environ

from redis import Redis
from rq import Queue
from rq.exceptions import DuplicateJobError
from rq.serializers import JSONSerializer
from sqlalchemy import and_, or_, select

from app.database import get_session_factory
from app.models import Review
from worker.analysis import JOB_TIMEOUT, process_review

QUEUE_NAME = "avisscope-reviews"


def review_queue() -> Queue:
    return Queue(QUEUE_NAME, connection=Redis.from_url(
        environ["REDIS_URL"], socket_connect_timeout=5
    ), serializer=JSONSerializer)


def dispatch_pending(queue: Queue, limit: int = 200) -> int:
    due = Review.analysis_next_at <= datetime.now(UTC)
    if environ.get("REVIEW_ANALYZER", "").strip():
        due = or_(due, and_(Review.status == "pending", Review.analysis_next_at.is_(None)))
    with get_session_factory()() as db:
        rows = db.execute(
            select(Review.organization_id, Review.id, Review.analysis_attempts, Review.analysis_epoch)
            .where(Review.status.in_(["pending", "processing"]), due)
            .order_by(Review.analysis_next_at.nulls_first(), Review.id)
            .limit(limit)
        ).all()

    count = 0
    for organization_id, review_id, attempts, epoch in rows:
        try:
            queue.enqueue(
                process_review, organization_id, review_id, attempts, epoch,
                job_id=f"{queue.name}-{organization_id}-{review_id}-{attempts}" + (f"-{epoch}" if epoch else ""),
                unique=True, job_timeout=JOB_TIMEOUT, ttl=600, result_ttl=0, failure_ttl=60,
            )
        except DuplicateJobError:
            continue
        count += 1
    return count
