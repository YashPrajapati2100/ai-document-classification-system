import hashlib
import json
import logging
import mimetypes
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import OperationalError

from app import config
from app.ml import (
    DEFAULT_CATEGORIES, L1Model, Unsupported, assert_labels_in_taxonomy, classify, extract_text, llm_from_config,
    load_artifact, propose_splits, save_artifact, sniff,
)
from app.tenancy import apply_tenant
from app.textcrypt import open_text, seal_text
from app.security import hash_password
from app.models import AuditLog, Category, Classification, Document, Feedback, ModelVersion, ProcessingJob, Tenant, TaxonomyVersion, User, utcnow
from app.storage import get_storage

log = logging.getLogger(__name__)

_active = {}  # tenant_id -> (version, model): the active model, cached per process


def active_model(db, tenant_id):
    row = db.scalar(select(ModelVersion).where(ModelVersion.tenant_id == tenant_id, ModelVersion.is_active.is_(True)))
    if row is None:
        return None
    cached = _active.get(tenant_id)
    if cached and cached[0] == row.version:
        return cached[1]
    model = load_artifact(Path(row.artifact_path), row.artifact_sha256)  # checksum verified before unpickling
    model.version = row.version
    _active[tenant_id] = (row.version, model)
    return model


def cat_dict(c):
    return {"name": c.name, "description": c.description, "keywords": [k for k in c.keywords.split(",") if k],
            "auto_threshold": c.auto_threshold, "unknown_below": c.unknown_below, "always_review": c.always_review}


def tenant_categories(db, tenant_id):
    rows = db.scalars(select(Category).where(Category.tenant_id == tenant_id).order_by(Category.name))
    return [cat_dict(c) for c in rows]


def store_upload(db, user, filename, data):
    """Validate, deduplicate, store the original and create a queued job.
    Returns (document, job, duplicate). The job is None for duplicates."""
    if not data:
        raise HTTPException(422, "The file is empty.")
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "The file is too large.")
    name = Path(filename).name or "upload"
    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Document).where(Document.tenant_id == user.tenant_id, Document.sha256 == digest))
    if existing is not None:
        # A duplicate is returned as-is. If its job never reached the queue, the caller dispatches it now.
        pending = db.scalar(select(ProcessingJob).where(ProcessingJob.document_id == existing.id)
                            .order_by(ProcessingJob.id.desc()).limit(1))
        undispatched = pending is not None and pending.state == "queued" and pending.dispatched_at is None
        return existing, pending if undispatched else None, True
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    ext = ext if ext.isalnum() and len(ext) <= 8 else "bin"  # the upload never chooses path characters
    ref = get_storage().put(user.tenant_id, f"{digest}.{ext}", data)  # encrypted at rest
    doc = Document(tenant_id=user.tenant_id, uploaded_by=user.id, filename=name,
                   mime=mimetypes.guess_type(name)[0] or "application/octet-stream", size=len(data),
                   sha256=digest, storage_path=ref, status="queued")
    db.add(doc)
    db.flush()
    job = ProcessingJob(tenant_id=user.tenant_id, document_id=doc.id, state="queued")
    db.add(job)
    db.add(AuditLog(tenant_id=user.tenant_id, user_id=user.id, action="upload", detail=f"document {doc.id}"))
    db.commit()
    return doc, job, False


def run_processing_job(db, job_id, task_id="", lease_seconds=900):
    """Process one job, with at most one worker holding it at a time.

    The claim is a single conditional UPDATE. It succeeds only for a queued job, for a running job already held by
    this same task (a retry of the task), or for a running job whose worker has been silent past the lease. Any other
    job is left alone, so a job delivered twice is processed once. Results replace earlier ones, so a retry never
    duplicates them. Returns the document's status."""
    now = utcnow()
    lease_start = now - timedelta(seconds=lease_seconds)
    claimed = db.execute(update(ProcessingJob).where(ProcessingJob.id == job_id, or_(
        ProcessingJob.state == "queued",
        and_(ProcessingJob.state == "running",
             or_(ProcessingJob.task_id == task_id, ProcessingJob.updated_at < lease_start)),
    )).values(state="running", task_id=task_id, attempts=ProcessingJob.attempts + 1, updated_at=now)).rowcount
    db.commit()
    job = db.get(ProcessingJob, job_id)
    if job is None:
        return None
    db.refresh(job)
    apply_tenant(db, job.tenant_id)
    doc = db.get(Document, job.document_id)
    db.refresh(doc)
    if not claimed:
        return doc.status  # finished, or held by another live worker
    doc.status, doc.reason = "processing", ""
    db.commit()
    try:
        data = get_storage().get(doc.tenant_id, doc.storage_path)
        kind = sniff(data, doc.filename)
        text = extract_text(kind, data)[:200_000]
        model = active_model(db, doc.tenant_id)
        final, stages = classify(text, doc.filename, tenant_categories(db, doc.tenant_id), model, llm_from_config())
        db.refresh(job)
        if job.state != "running" or job.task_id != task_id:
            db.rollback()
            log.warning("Job %s was taken over by another worker; discarding this result", job_id)
            return None
        db.execute(delete(Classification).where(Classification.document_id == doc.id))
        doc.text = seal_text(doc.tenant_id, doc.id, text)  # encrypted at rest
        doc.status, doc.label, doc.confidence = final.route, final.label, final.confidence
        doc.method, doc.evidence, doc.reason = (final.method if final.label else ""), final.evidence, final.reason
        doc.model_version = model.version if model is not None and any(s.method == "L1" for s in stages) else None
        doc.taxonomy_version = current_taxonomy_version(db, doc.tenant_id)
        proposal = propose_splits(data, tenant_categories(db, doc.tenant_id), model) if kind == "pdf" else None
        doc.split_proposal = json.dumps(proposal) if proposal else None
        for s in stages:
            db.add(Classification(document_id=doc.id, method=s.method, label=s.label, confidence=s.confidence, detail=s.detail))
        job.state, job.error = "succeeded", ""
        db.commit()
    except OperationalError:
        db.rollback()
        raise  # transient database error: Celery retries with backoff, and the same task may reclaim the job
    except Exception as e:  # record the failure without exposing internals; the traceback goes to the server log
        db.rollback()
        log.exception("Processing failed for job %s", job_id)
        doc, job = db.get(Document, job.document_id), db.get(ProcessingJob, job_id)
        reason = str(e) if isinstance(e, Unsupported) else "Processing failed. An operator can retry this job."
        doc.status, doc.reason, job.state, job.error = "failed", reason, "failed", reason
        db.commit()
    return doc.status


def dispatch_job(db, job, enqueue, bulk=False):
    """Hand a committed job to the queue. A refused message is recorded and the job stays queued for the recovery
    sweep, so an upload is never lost because the broker was briefly unavailable. Returns True if the queue accepted it."""
    db.commit()  # release locks before a task (possibly eager) runs in another session
    try:
        enqueue(job.id, bulk=bulk)
    except Exception as e:
        job.dispatch_attempts = (job.dispatch_attempts or 0) + 1
        job.last_dispatch_error = type(e).__name__[:200]
        db.commit()
        log.warning("Could not queue job %s (attempt %s): %s", job.id, job.dispatch_attempts, type(e).__name__)
        return False
    job.dispatched_at = utcnow()
    db.commit()
    return True


def recover_jobs(db, enqueue, grace_seconds=60, lease_seconds=900, limit=500):
    """Dispatch jobs that were saved but never reached the queue, and running jobs whose worker went silent.
    Safe to repeat: a job delivered twice is still processed once, because the claim is atomic."""
    now = utcnow()
    grace = now - timedelta(seconds=grace_seconds)
    lease = now - timedelta(seconds=lease_seconds)
    jobs = db.scalars(select(ProcessingJob).where(or_(
        and_(ProcessingJob.state == "queued", ProcessingJob.created_at < grace,
             or_(ProcessingJob.dispatched_at.is_(None), ProcessingJob.dispatched_at < lease)),
        and_(ProcessingJob.state == "running", ProcessingJob.updated_at < lease),
    )).limit(limit)).all()
    dispatched = sum(1 for job in jobs if dispatch_job(db, job, enqueue))
    return {"examined": len(jobs), "dispatched": dispatched}


def review_summary(db, user):
    """Queue counts for a reviewer: documents waiting for a person, and how many decisions this reviewer made."""
    statuses = db.scalars(select(Document.status).where(Document.tenant_id == user.tenant_id)).all()
    mine = db.scalars(select(Feedback.id).where(Feedback.tenant_id == user.tenant_id, Feedback.reviewer_id == user.id)).all()
    return {"pending": sum(1 for s in statuses if s in ("review", "unknown")), "reviewed_by_me": len(mine)}


def create_organization(db, org_name, email, password):
    """Create a tenant with its first organization administrator and the default taxonomy. The caller commits."""
    tenant = Tenant(name=org_name)
    db.add(tenant)
    db.flush()
    user = User(tenant_id=tenant.id, email=email, password_hash=hash_password(password), role="org_admin")
    db.add(user)
    db.flush()
    for c in DEFAULT_CATEGORIES:
        db.add(Category(tenant_id=tenant.id, name=c["name"], description=c["description"],
                        keywords=",".join(c["keywords"]), auto_threshold=c["auto_threshold"],
                        unknown_below=c["unknown_below"], always_review=c["always_review"]))
    db.add(AuditLog(tenant_id=tenant.id, user_id=user.id, action="register", detail=org_name))
    snapshot_taxonomy(db, tenant.id, user.id, "default taxonomy")
    return tenant, user


def record_review(db, doc, user, label, comment="", decision="correct", reason="", previous_label=""):
    """A person's decision on a document. Reviewed documents become training data for the next model version."""
    doc.final_label, doc.status = label, "reviewed"
    db.add(Feedback(tenant_id=doc.tenant_id, document_id=doc.id, reviewer_id=user.id, label=label, comment=comment,
                    decision=decision, reason=reason, previous_label=previous_label))
    db.add(AuditLog(tenant_id=doc.tenant_id, user_id=user.id, action="review",
                    detail=f"document {doc.id} {decision} -> {label}"))


def train_tenant_model(db, tenant_id, user_id):
    """Train a new model version from reviewed documents. The version stays inactive until an administrator approves
    it. Raises ValueError when there isn't enough reviewed data. The caller's session commits."""
    rows = db.scalars(select(Document).where(Document.tenant_id == tenant_id, Document.status == "reviewed",
                                             Document.final_label.not_in(["", "Other"]))).all()
    rows = [d for d in rows if d.text]
    rules = {c["name"]: {"auto_threshold": c["auto_threshold"], "always_review": c["always_review"]}
             for c in tenant_categories(db, tenant_id)}
    model = L1Model.train([open_text(d.tenant_id, d.id, d.text) for d in rows], [d.final_label for d in rows], rules=rules)
    version = (db.scalar(select(func.max(ModelVersion.version)).where(ModelVersion.tenant_id == tenant_id)) or 0) + 1
    path = config.STORAGE_DIR / "models" / str(tenant_id) / f"v{version}.joblib"
    sha = save_artifact(model, path)
    metrics = {**model.metrics, "trained_on": len(rows), "trained_by": user_id}
    db.add(ModelVersion(tenant_id=tenant_id, version=version, artifact_path=str(path), artifact_sha256=sha,
                        metrics_json=json.dumps(metrics), is_active=False))
    db.add(AuditLog(tenant_id=tenant_id, user_id=user_id, action="train_model", detail=f"version {version}"))
    db.commit()
    return {"version": version, "metrics": metrics}


def activate_model_version(db, tenant_id, version, user_id):
    """Approve a model version: it becomes the tenant's single active version. Returns the row, or None."""
    row = db.scalar(select(ModelVersion).where(ModelVersion.tenant_id == tenant_id, ModelVersion.version == version))
    if row is None:
        return None
    model = load_artifact(Path(row.artifact_path), row.artifact_sha256)  # IntegrityError if the file changed
    assert_labels_in_taxonomy(model, [c["name"] for c in tenant_categories(db, tenant_id)])  # ValueError if stale
    db.execute(update(ModelVersion).where(ModelVersion.tenant_id == tenant_id).values(is_active=False))
    row.is_active = True
    db.add(AuditLog(tenant_id=tenant_id, user_id=user_id, action="activate_model", detail=f"version {version}"))
    db.commit()
    return row


def snapshot_taxonomy(db, tenant_id, user_id, change):
    """Record the organization's whole taxonomy as its next version. The caller commits."""
    cats = db.scalars(select(Category).where(Category.tenant_id == tenant_id).order_by(Category.name)).all()
    snapshot = [{"name": c.name, "description": c.description, "keywords": c.keywords, "auto_threshold": c.auto_threshold,
                 "unknown_below": c.unknown_below, "always_review": c.always_review} for c in cats]
    version = current_taxonomy_version(db, tenant_id) + 1 if current_taxonomy_version(db, tenant_id) else 1
    db.add(TaxonomyVersion(tenant_id=tenant_id, version=version, change=change[:200],
                           snapshot_json=json.dumps(snapshot), created_by=user_id))
    return version


def current_taxonomy_version(db, tenant_id):
    """The newest taxonomy version of the organization, or None before any was recorded."""
    return db.scalar(select(func.max(TaxonomyVersion.version)).where(TaxonomyVersion.tenant_id == tenant_id))


def pages_to_pdf(data, first, last):
    """A new PDF made of pages first..last (0-based, inclusive) of data."""
    import fitz
    src = fitz.open(stream=data, filetype="pdf")
    out = fitz.open()
    try:
        out.insert_pdf(src, from_page=first, to_page=last)
        return out.tobytes()
    finally:
        out.close()
        src.close()
