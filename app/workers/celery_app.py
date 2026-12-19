from celery import Celery

from app import config

celery_app = Celery("document_classification", broker=config.REDIS_URL, include=["app.workers.tasks"])
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_queue="interactive",
    task_always_eager=config.CELERY_EAGER,
    task_eager_propagates=config.CELERY_EAGER,
)

celery_app.conf.beat_schedule = {
    "recover-jobs": {"task": "documents.recover", "schedule": 60.0},
}
