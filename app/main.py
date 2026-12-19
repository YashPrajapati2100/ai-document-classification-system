import hashlib
import hmac
import json
import logging
import re
import secrets
from datetime import timedelta
from collections import Counter
from typing import Literal
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text

from app import config
from app.logging_config import configure_logging
from app.ml import L1Model
from app.scanner import Infected, ScannerUnavailable, scan_bytes
from app.services import (
    activate_model_version, cat_dict, create_organization, dispatch_job, pages_to_pdf, record_review, review_summary,
    snapshot_taxonomy, store_upload, tenant_categories, train_tenant_model,
)
from app.workers.tasks import enqueue
from app.ml import IntegrityError as ArtifactIntegrityError
from app.storage import StorageError, get_storage
from app.models import AuditLog, Category, Classification, Document, Feedback, ModelVersion, ProcessingJob, SessionLocal, TaxonomyVersion, User, get_db, init_db, utcnow
from app.mailer import MailNotConfigured, send_email
from app.pii import shown
from app.tenancy import allow_all_tenants
from app.textcrypt import open_text
from app.ratelimit import store
from app.models import PasswordReset
from app.security import (
    ROLES, accounts_only, clear_login_failures, current_user, end_session, hash_password, login_blocked, make_token,
    needs_rehash, record_login_failure, require, start_session, verify_password,
)

log = logging.getLogger(__name__)
_models: dict[int, L1Model] = {}  # tenant_id -> trained L1 model, loaded from disk on demand
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Document Classification Core", version="0.1.0", lifespan=lifespan)
api = APIRouter()  # every business route is registered here and mounted under /api/v1
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
configure_logging()


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if not request.url.path.startswith(("/docs", "/openapi")):
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.get("/health/live")
def health_live():
    return {"status": "ok"}


@app.get("/metrics")
def metrics(request: Request, db=Depends(get_db)):
    """Prometheus text metrics for operators. Off unless METRICS_TOKEN is set, and the token is required."""
    if not config.METRICS_TOKEN:
        raise HTTPException(404, "Not found")
    if not hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {config.METRICS_TOKEN}"):
        raise HTTPException(401, "Invalid metrics token")
    allow_all_tenants(db)  # an operator view across organizations
    lines = ["# HELP documents_total Documents by processing status", "# TYPE documents_total gauge"]
    for status, n in db.execute(select(Document.status, func.count()).group_by(Document.status)).all():
        lines.append(f'documents_total{{status="{status}"}} {n}')
    lines += ["# HELP jobs_total Processing jobs by state", "# TYPE jobs_total gauge"]
    for state, n in db.execute(select(ProcessingJob.state, func.count()).group_by(ProcessingJob.state)).all():
        lines.append(f'jobs_total{{state="{state}"}} {n}')
    oldest = db.scalar(select(func.min(ProcessingJob.created_at)).where(ProcessingJob.state == "queued"))
    age = 0.0
    if oldest is not None:
        oldest = oldest if oldest.tzinfo else oldest.replace(tzinfo=utcnow().tzinfo)
        age = max(0.0, (utcnow() - oldest).total_seconds())
    lines += ["# HELP oldest_queued_job_age_seconds Age of the oldest job waiting for a worker",
              "# TYPE oldest_queued_job_age_seconds gauge", f"oldest_queued_job_age_seconds {age:.1f}"]
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


@app.get("/health/ready")
def health_ready(response: Response):
    checks = {}
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"
    if config.CELERY_EAGER:
        checks["queue"] = "eager"
    else:
        try:
            import redis
            redis.Redis.from_url(config.REDIS_URL, socket_connect_timeout=2, socket_timeout=2).ping()
            checks["queue"] = "ok"
        except Exception:
            checks["queue"] = "error"
    ready = all(v in ("ok", "eager") for v in checks.values())
    if not ready:
        response.status_code = 503
    return {"status": "ready" if ready else "degraded", "checks": checks}


class RegisterIn(BaseModel):
    org_name: str = Field(min_length=2, max_length=200)
    email: str = Field(max_length=255, pattern=EMAIL)
    password: str = Field(min_length=10, max_length=200)


class LoginIn(BaseModel):
    email: str
    password: str


class UserIn(BaseModel):
    email: str = Field(max_length=255, pattern=EMAIL)
    password: str = Field(min_length=10, max_length=200)
    role: str


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    keywords: list[str] = []
    auto_threshold: float = Field(default=0.9, ge=0, le=1)
    unknown_below: float = Field(default=0.5, ge=0, le=1)
    always_review: bool = False


class ReviewIn(BaseModel):
    label: str = Field(default="", max_length=120)  # empty: keep the classifier's answer
    decision: Literal["approve", "correct"] | None = None
    reason: str = Field(default="", max_length=500)
    comment: str = Field(default="", max_length=1000)


def audit(db, user, action, detail=""):
    db.add(AuditLog(tenant_id=user.tenant_id, user_id=user.id, action=action, detail=detail))


def doc_out(d):
    return {"id": d.id, "filename": d.filename, "status": d.status, "label": d.label, "confidence": round(d.confidence, 3),
            "method": d.method, "evidence": shown(d.evidence), "reason": shown(d.reason), "final_label": d.final_label,
            "excerpt": shown(open_text(d.tenant_id, d.id, d.text)[:500]), "model_version": d.model_version, "taxonomy_version": d.taxonomy_version}


def get_doc(db, user, doc_id):
    doc = db.scalar(select(Document).where(Document.id == doc_id, Document.tenant_id == user.tenant_id))
    if doc is None:  # same answer whether the document is missing or belongs to another tenant
        raise HTTPException(404, "Document not found")
    return doc


def version_out(row, full=False):
    metrics = json.loads(row.metrics_json)
    out = {"version": row.version, "is_active": row.is_active, "created_at": row.created_at.isoformat(),
           "accuracy": metrics.get("accuracy"), "macro_f1": metrics.get("macro_f1"), "labels": metrics.get("labels", [])}
    if full:
        out["metrics"] = metrics
    return out


def get_version_row(db, user, version):
    row = db.scalar(select(ModelVersion).where(ModelVersion.tenant_id == user.tenant_id, ModelVersion.version == version))
    if row is None:
        raise HTTPException(404, "Model version not found")
    return row


def _accept(db, user, filename, data, bulk=False):
    """Scan, store an upload and queue its job. In eager mode (tests) processing finishes before this returns."""
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "The file is too large.")
    try:
        scan_bytes(data)
    except Infected:
        audit(db, user, "upload_rejected", f"{filename}: malware signature")
        db.commit()
        raise HTTPException(422, "The file was rejected by malware scanning.")
    except ScannerUnavailable:
        raise HTTPException(503, "Malware scanning is unavailable, so the file was not stored. Try again shortly.")
    doc, job, duplicate = store_upload(db, user, filename, data)
    if job is not None:
        dispatch_job(db, job, enqueue, bulk=bulk)
        db.refresh(doc)
    return {**doc_out(doc), "duplicate": duplicate}


def token_for(user):
    return {"access_token": make_token(user), "token_type": "bearer"}


@api.post("/auth/register", dependencies=[Depends(accounts_only)])
def register(body: RegisterIn, response: Response, db=Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(409, "Email already registered")
    _, user = create_organization(db, body.org_name, body.email, body.password)
    db.commit()
    return {"access_token": start_session(response, user), "token_type": "bearer"}


@api.post("/auth/login", dependencies=[Depends(accounts_only)])
def login(body: LoginIn, response: Response, db=Depends(get_db)):
    key = body.email.strip().lower()
    if login_blocked(key):
        raise HTTPException(429, "Too many failed sign-in attempts. Try again in 15 minutes.")
    user = db.scalar(select(User).where(User.email == body.email))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        record_login_failure(key)
        raise HTTPException(401, "Invalid email or password")
    clear_login_failures(key)
    if needs_rehash(user.password_hash):  # move PBKDF2 hashes to Argon2 on a successful sign-in
        user.password_hash = hash_password(body.password)
        db.commit()
    return {"access_token": start_session(response, user), "token_type": "bearer"}


@api.post("/auth/logout", dependencies=[Depends(accounts_only)])
def logout(response: Response, user: User = Depends(current_user), db=Depends(get_db)):
    """End this session everywhere: every token issued before now stops working, and the cookies are cleared."""
    user.session_version += 1
    db.commit()
    end_session(response)
    return {"status": "signed out"}


class PasswordResetRequestIn(BaseModel):
    email: str = Field(max_length=255)


class PasswordResetConfirmIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=10, max_length=200)


RESET_TTL_MINUTES = 30
RESET_MAX_REQUESTS_PER_HOUR = 5


def _aware(moment):
    return moment if moment.tzinfo else moment.replace(tzinfo=utcnow().tzinfo)


@api.post("/auth/password-reset", status_code=202, dependencies=[Depends(accounts_only)])
def request_password_reset(body: PasswordResetRequestIn, db=Depends(get_db)):
    """Always answers the same way, so the response doesn't reveal whether an account exists."""
    email = body.email.strip()
    if store().incr(f"reset-requests:{email.lower()}", 3600) <= RESET_MAX_REQUESTS_PER_HOUR:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None and user.is_active:
            token = secrets.token_urlsafe(32)
            db.add(PasswordReset(user_id=user.id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                                 expires_at=utcnow() + timedelta(minutes=RESET_TTL_MINUTES)))
            db.commit()
            link = f"{config.PUBLIC_APP_URL}/reset-password?token={token}"
            try:
                send_email(user.email, "Reset your password",
                           f"Open this link to choose a new password. It expires in {RESET_TTL_MINUTES} minutes "
                           f"and works once:\n\n{link}\n\nIf you didn't ask for this, ignore this e-mail.\n")
            except MailNotConfigured:
                log.error("Password reset e-mail not sent: SMTP_HOST is not configured")
            except Exception as e:
                log.error("Password reset e-mail not sent (%s)", type(e).__name__)
    return {"status": "If the address has an account, a reset link has been sent."}


@api.post("/auth/password-reset/confirm", dependencies=[Depends(accounts_only)])
def confirm_password_reset(body: PasswordResetConfirmIn, db=Depends(get_db)):
    invalid = HTTPException(400, "This reset link is invalid or has expired.")
    reset = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == hashlib.sha256(body.token.encode()).hexdigest()))
    if reset is None or reset.used_at is not None or _aware(reset.expires_at) < utcnow():
        raise invalid
    user = db.get(User, reset.user_id)
    if user is None or not user.is_active:
        raise invalid
    user.password_hash = hash_password(body.password)
    user.session_version += 1  # every existing session ends
    reset.used_at = utcnow()
    db.add(AuditLog(tenant_id=user.tenant_id, user_id=user.id, action="password_reset", detail="changed with a reset link"))
    db.commit()
    return {"status": "Password changed. Sign in with the new password."}


@api.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email, "role": user.role, "tenant_id": user.tenant_id}


@api.post("/users")
def create_user(body: UserIn, admin: User = Depends(require("manage_users")), db=Depends(get_db)):
    if body.role not in ROLES:
        raise HTTPException(422, "Unknown role")
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(409, "Email already registered")
    user = User(tenant_id=admin.tenant_id, email=body.email, password_hash=hash_password(body.password), role=body.role)
    db.add(user)
    db.flush()
    audit(db, admin, "create_user", f"user {user.id} as {body.role}")
    db.commit()
    return {"id": user.id, "email": user.email, "role": user.role}


@api.get("/categories")
def list_categories(user: User = Depends(current_user), db=Depends(get_db)):
    return tenant_categories(db, user.tenant_id)


@api.post("/categories", status_code=201)
def create_category(body: CategoryIn, user: User = Depends(require("manage_categories")), db=Depends(get_db)):
    if body.unknown_below > body.auto_threshold:
        raise HTTPException(422, "unknown_below must not exceed auto_threshold")
    if db.scalar(select(Category).where(Category.tenant_id == user.tenant_id, Category.name == body.name)):
        raise HTTPException(409, "Category already exists")
    keywords = ",".join(k.strip().lower() for k in body.keywords if k.strip())
    db.add(Category(tenant_id=user.tenant_id, name=body.name, description=body.description, keywords=keywords,
                    auto_threshold=body.auto_threshold, unknown_below=body.unknown_below, always_review=body.always_review))
    audit(db, user, "create_category", body.name)
    snapshot_taxonomy(db, user.tenant_id, user.id, f"create {body.name}")
    db.commit()
    return {"name": body.name}


@api.post("/documents")
def upload(file: UploadFile = File(...), user: User = Depends(require("upload")), db=Depends(get_db)):
    return _accept(db, user, file.filename or "upload", file.file.read(config.MAX_UPLOAD_BYTES + 1))


@api.get("/documents")
def list_documents(status: str | None = None, user: User = Depends(current_user), db=Depends(get_db)):
    query = select(Document).where(Document.tenant_id == user.tenant_id)
    if status:
        query = query.where(Document.status == status)
    return [doc_out(d) for d in db.scalars(query.order_by(Document.id.desc()).limit(200))]


@api.get("/documents/{doc_id}")
def get_one(doc_id: int, user: User = Depends(current_user), db=Depends(get_db)):
    doc = get_doc(db, user, doc_id)
    stages = db.scalars(select(Classification).where(Classification.document_id == doc.id).order_by(Classification.id))
    return {**doc_out(doc), "stages": [{"method": s.method, "label": s.label, "confidence": round(s.confidence, 3), "detail": s.detail} for s in stages]}


@api.post("/documents/{doc_id}/review")
def review(doc_id: int, body: ReviewIn, user: User = Depends(require("review")), db=Depends(get_db)):
    """Approve the classifier's answer, or correct it. A correction needs a reason."""
    doc = get_doc(db, user, doc_id)
    if doc.status not in ("review", "unknown", "reviewed", "auto"):
        raise HTTPException(409, "This document is not ready for review")
    predicted = doc.label or ""
    label = body.label.strip() or predicted
    if not label:
        raise HTTPException(422, "Choose a category before approving this document")
    allowed = {c["name"] for c in tenant_categories(db, user.tenant_id)} | {"Other"}
    if label not in allowed:
        raise HTTPException(422, "Label must be a category or Other")
    decision = body.decision or ("approve" if label == predicted else "correct")
    if decision == "approve" and label != predicted:
        raise HTTPException(422, "To approve, keep the classifier's label. To change it, choose correct.")
    if decision == "correct" and label == predicted:
        raise HTTPException(422, "The label is unchanged. Approve the document instead.")
    if decision == "correct" and predicted and not body.reason.strip():
        raise HTTPException(422, "Give a reason when you correct the classifier's label.")
    record_review(db, doc, user, label, body.comment, decision=decision, reason=body.reason.strip(), previous_label=predicted)
    db.commit()
    return doc_out(doc)


@api.get("/documents/{doc_id}/split-proposal")
def document_split_proposal(doc_id: int, user: User = Depends(current_user), db=Depends(get_db)):
    """Where a multi-document PDF probably changes type. A suggestion for review only: nothing is split automatically."""
    doc = get_doc(db, user, doc_id)
    return {"suggested": json.loads(doc.split_proposal) if doc.split_proposal else None}


@api.post("/documents/{doc_id}/split/apply")
def apply_split(doc_id: int, user: User = Depends(require("upload")), db=Depends(get_db)):
    """Create one document per suggested segment. The original is kept. Each part is stored, encrypted and classified
    on its own, and records the original as its parent."""
    doc = get_doc(db, user, doc_id)
    if not doc.split_proposal:
        raise HTTPException(409, "There is no suggested split for this document")
    if doc.parent_document_id is not None:
        raise HTTPException(409, "A part of a split can't be split again")
    data = get_storage().get(doc.tenant_id, doc.storage_path)
    parts = []
    for seg in json.loads(doc.split_proposal):
        first, last = seg["pages"]
        part, job, duplicate = store_upload(db, user, f"{doc.filename.rsplit('.', 1)[0]} (pages {first}-{last}).pdf",
                                            pages_to_pdf(data, first - 1, last - 1))
        if not duplicate:
            part.parent_document_id = doc.id
            db.commit()
        if job is not None:
            dispatch_job(db, job, enqueue)
        parts.append(part.id)
    doc.split_proposal = None  # applied: it is not suggested again
    audit(db, user, "split_document", f"document {doc.id} into {len(parts)} parts")
    db.commit()
    return {"parent_id": doc.id, "parts": parts}


@api.get("/documents/{doc_id}/reviews")
def review_history(doc_id: int, user: User = Depends(require("review")), db=Depends(get_db)):
    """Every decision made on a document, newest first, within the caller's organization."""
    doc = get_doc(db, user, doc_id)
    rows = db.execute(select(Feedback, User.email).join(User, User.id == Feedback.reviewer_id)
                      .where(Feedback.document_id == doc.id, Feedback.tenant_id == user.tenant_id)
                      .order_by(Feedback.id.desc())).all()
    return [{"id": f.id, "reviewer_email": email, "decision": f.decision, "previous_label": f.previous_label,
             "label": f.label, "reason": f.reason, "comment": f.comment, "created_at": f.created_at.isoformat()}
            for f, email in rows]


@api.get("/review/workload")
def review_workload(user: User = Depends(require("analytics")), db=Depends(get_db)):
    """Decisions and corrections per reviewer, for administrators and document managers."""
    rows = db.execute(select(Feedback, User.email).join(User, User.id == Feedback.reviewer_id)
                      .where(Feedback.tenant_id == user.tenant_id)).all()
    totals = {}
    for f, email in rows:
        t = totals.setdefault(email, {"reviewer_email": email, "decisions": 0, "corrections": 0})
        t["decisions"] += 1
        t["corrections"] += f.decision == "correct"
    return sorted(totals.values(), key=lambda t: -t["decisions"])


@api.post("/model/train")
def train(user: User = Depends(require("train")), db=Depends(get_db)):
    try:
        return train_tenant_model(db, user.tenant_id, user.id)  # trained, but inactive until approved
    except ValueError as e:  # not enough reviewed documents in enough categories
        raise HTTPException(409, str(e))


@api.get("/model/versions")
def list_versions(user: User = Depends(require("analytics")), db=Depends(get_db)):
    rows = db.scalars(select(ModelVersion).where(ModelVersion.tenant_id == user.tenant_id).order_by(ModelVersion.version.desc()))
    return [version_out(r) for r in rows]


@api.get("/model/versions/{version}")
def get_version(version: int, user: User = Depends(require("analytics")), db=Depends(get_db)):
    return version_out(get_version_row(db, user, version), full=True)


@api.post("/model/versions/{version}/activate")
def activate_version(version: int, user: User = Depends(require("train")), db=Depends(get_db)):
    try:
        row = activate_model_version(db, user.tenant_id, version, user.id)
    except (ArtifactIntegrityError, ValueError) as e:
        raise HTTPException(409, str(e))
    if row is None:
        raise HTTPException(404, "Model version not found")
    return version_out(row)


@api.get("/review/summary")
def review_summary_endpoint(user: User = Depends(require("review")), db=Depends(get_db)):
    return review_summary(db, user)


@api.get("/audit")
def audit_log(limit: int = 50, before_id: int | None = None, user: User = Depends(require("manage_users")),
              db=Depends(get_db)):
    """Audit entries for the caller's organization, newest first. Administrators only."""
    limit = max(1, min(limit, 200))
    query = (select(AuditLog, User.email).join(User, User.id == AuditLog.user_id)
             .where(AuditLog.tenant_id == user.tenant_id))
    if before_id:
        query = query.where(AuditLog.id < before_id)
    rows = db.execute(query.order_by(AuditLog.id.desc()).limit(limit)).all()
    return [{"id": a.id, "action": a.action, "detail": a.detail, "user_email": email,
             "created_at": a.created_at.isoformat()} for a, email in rows]


class UserPatch(BaseModel):
    role: str | None = None
    is_active: bool | None = None


@api.get("/users")
def list_users(admin: User = Depends(require("manage_users")), db=Depends(get_db)):
    rows = db.scalars(select(User).where(User.tenant_id == admin.tenant_id).order_by(User.id)).all()
    return [{"id": u.id, "email": u.email, "role": u.role, "is_active": u.is_active} for u in rows]


@api.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, admin: User = Depends(require("manage_users")), db=Depends(get_db)):
    target = db.scalar(select(User).where(User.id == user_id, User.tenant_id == admin.tenant_id))
    if target is None:
        raise HTTPException(404, "User not found")
    if target.id == admin.id and (body.is_active is False or (body.role is not None and body.role != admin.role)):
        raise HTTPException(422, "You can't change your own role or deactivate yourself.")
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(422, "Unknown role")
        target.role = body.role
    if body.is_active is not None:
        target.is_active = body.is_active
        if not body.is_active:
            target.session_version += 1  # ends the user's sessions at once
    audit(db, admin, "update_user", f"user {target.id}: role={target.role}, active={target.is_active}")
    db.commit()
    return {"id": target.id, "email": target.email, "role": target.role, "is_active": target.is_active}


@api.get("/analytics/summary")
def summary(user: User = Depends(require("analytics")), db=Depends(get_db)):
    docs = db.scalars(select(Document).where(Document.tenant_id == user.tenant_id)).all()
    reviewed_all = [d for d in docs if d.status == "reviewed"]  # every decision a person made
    comparable = [d for d in reviewed_all if d.label]  # agreement needs a suggested label to compare with
    agree = sum(d.final_label == d.label for d in comparable)
    return {"total": len(docs), "by_status": dict(Counter(d.status for d in docs)),
            "by_method": dict(Counter(d.method for d in docs if d.method)), "reviewed": len(reviewed_all),
            "reviewer_agreement": round(agree / len(comparable), 3) if comparable else None}


@api.post("/documents/bulk")
def upload_bulk(files: list[UploadFile] = File(...), user: User = Depends(require("upload")), db=Depends(get_db)):
    if len(files) > 50:
        raise HTTPException(422, "At most 50 files per bulk upload")
    results = []
    for f in files:
        try:
            results.append(_accept(db, user, f.filename or "upload", f.file.read(config.MAX_UPLOAD_BYTES + 1), bulk=True))
        except HTTPException as e:
            results.append({"filename": f.filename, "error": e.detail})
    return results


def job_out(job, doc):
    return {"id": job.id, "document_id": job.document_id, "filename": doc.filename, "state": job.state,
            "attempts": job.attempts, "error": job.error, "status": doc.status}


def get_job(db, user, job_id):
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.tenant_id == user.tenant_id))
    if job is None:
        raise HTTPException(404, "Job not found")
    return job


@api.get("/jobs")
def list_jobs(state: str | None = None, user: User = Depends(current_user), db=Depends(get_db)):
    query = select(ProcessingJob).where(ProcessingJob.tenant_id == user.tenant_id)
    if state:
        query = query.where(ProcessingJob.state == state)
    return [job_out(j, db.get(Document, j.document_id)) for j in db.scalars(query.order_by(ProcessingJob.id.desc()).limit(200))]


@api.get("/jobs/{job_id}")
def job_detail(job_id: int, user: User = Depends(current_user), db=Depends(get_db)):
    job = get_job(db, user, job_id)
    return job_out(job, db.get(Document, job.document_id))


@api.post("/jobs/{job_id}/retry")
def retry_job(job_id: int, user: User = Depends(require("upload")), db=Depends(get_db)):
    job = get_job(db, user, job_id)
    if job.state != "failed":
        raise HTTPException(409, "Only failed jobs can be retried")
    doc = db.get(Document, job.document_id)
    job.state, doc.status, doc.reason = "queued", "queued", ""
    audit(db, user, "retry_job", f"job {job.id}")
    db.commit()
    dispatch_job(db, job, enqueue)
    db.refresh(job)
    db.refresh(doc)
    return job_out(job, doc)


@api.get("/documents/{doc_id}/file")
def download_document(doc_id: int, user: User = Depends(current_user), db=Depends(get_db)):
    doc = get_doc(db, user, doc_id)
    try:
        data = get_storage().get(user.tenant_id, doc.storage_path)
    except StorageError:  # missing, tampered with, or outside this tenant's storage
        raise HTTPException(404, "File not found")
    audit(db, user, "download", f"document {doc.id}")
    db.commit()
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", doc.filename) or "document"
    return Response(content=data, media_type=doc.mime, headers={
        "Content-Disposition": f'attachment; filename="{safe_name}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })


@api.get("/categories/versions")
def taxonomy_versions(user: User = Depends(require("manage_categories")), db=Depends(get_db)):
    """Every taxonomy version of the organization, newest first (without the snapshots)."""
    rows = db.scalars(select(TaxonomyVersion).where(TaxonomyVersion.tenant_id == user.tenant_id)
                      .order_by(TaxonomyVersion.version.desc())).all()
    return [{"version": v.version, "change": v.change, "created_at": v.created_at.isoformat()} for v in rows]


@api.get("/categories/versions/{version}")
def taxonomy_snapshot(version: int, user: User = Depends(require("manage_categories")), db=Depends(get_db)):
    row = db.scalar(select(TaxonomyVersion).where(TaxonomyVersion.tenant_id == user.tenant_id,
                                                  TaxonomyVersion.version == version))
    if row is None:
        raise HTTPException(404, "Taxonomy version not found")
    return {"version": row.version, "change": row.change, "categories": json.loads(row.snapshot_json)}


@api.put("/categories/{name}")
def update_category(name: str, body: CategoryIn, user: User = Depends(require("manage_categories")), db=Depends(get_db)):
    if body.name != name:
        raise HTTPException(422, "A category's name can't be changed. Create a new category instead.")
    if body.unknown_below > body.auto_threshold:
        raise HTTPException(422, "unknown_below must not exceed auto_threshold")
    cat = db.scalar(select(Category).where(Category.tenant_id == user.tenant_id, Category.name == name))
    if cat is None:
        raise HTTPException(404, "Category not found")
    cat.description = body.description
    cat.keywords = ",".join(k.strip().lower() for k in body.keywords if k.strip())
    cat.auto_threshold, cat.unknown_below, cat.always_review = body.auto_threshold, body.unknown_below, body.always_review
    audit(db, user, "update_category", name)
    snapshot_taxonomy(db, user.tenant_id, user.id, f"update {name}")
    db.commit()
    return cat_dict(cat)


@api.delete("/categories/{name}")
def delete_category(name: str, user: User = Depends(require("manage_categories")), db=Depends(get_db)):
    cat = db.scalar(select(Category).where(Category.tenant_id == user.tenant_id, Category.name == name))
    if cat is None:
        raise HTTPException(404, "Category not found")
    used = db.scalar(select(func.count()).select_from(Document).where(
        Document.tenant_id == user.tenant_id, or_(Document.label == name, Document.final_label == name)))
    if used:
        raise HTTPException(409, f"{used} documents use this category. Re-label them before deleting it.")
    db.delete(cat)
    db.flush()
    audit(db, user, "delete_category", name)
    snapshot_taxonomy(db, user.tenant_id, user.id, f"delete {name}")
    db.commit()
    return {"deleted": name}

app.include_router(api, prefix="/api/v1")
