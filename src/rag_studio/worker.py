"""Standalone polling worker: processes queued jobs from the same database
the API writes to. Run alongside the API for durable background processing:
``rag-studio-worker`` (or ``python -m rag_studio.worker``).
"""

from __future__ import annotations

import logging
import time

from rag_studio.config import Settings
from rag_studio.db import make_session_factory
from rag_studio.ingestion import run_job_by_id
from rag_studio.models import IngestionJob

logger = logging.getLogger("rag_studio.worker")


def poll_once(session_factory, settings) -> int:
    db = session_factory()
    try:
        job = (
            db.query(IngestionJob)
            .filter(IngestionJob.status == "queued")
            .order_by(IngestionJob.created_at.asc())
            .first()
        )
        job_id = job.id if job else None
    finally:
        db.close()
    if job_id:
        run_job_by_id(session_factory, settings, job_id)
        return 1
    return 0


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    _engine, session_factory = make_session_factory(settings.database_url)
    logger.info("rag-studio-worker polling for queued jobs")
    while True:
        try:
            if poll_once(session_factory, settings) == 0:
                time.sleep(2.0)
        except KeyboardInterrupt:
            break
        except Exception:
            logger.exception("worker loop error")
            time.sleep(2.0)


if __name__ == "__main__":
    main()
