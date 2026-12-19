from sqlalchemy.exc import OperationalError

from app.models import SessionLocal
from app.services import recover_jobs, run_processing_job
from app.workers.celery_app import celery_app


@celery_app.task(name="documents.process", bind=True, acks_late=True, autoretry_for=(OperationalError,),
                 retry_backoff=2, retry_kwargs={"max_retries": 3})
def process_document_task(self, job_id):
    with SessionLocal() as db:
        return run_processing_job(db, job_id, task_id=self.request.id or "")


def enqueue(job_id, bulk=False):
    """Queue one processing job. Only the job id travels through Redis, never file contents."""
    process_document_task.apply_async(args=[job_id], queue="bulk" if bulk else "interactive")


@celery_app.task(name="documents.recover", ignore_result=True)
def recover_jobs_task():
    """Periodic sweep (Celery beat): dispatch jobs that never reached the queue, and reclaim silent workers' jobs."""
    with SessionLocal() as db:
        return recover_jobs(db, enqueue)
