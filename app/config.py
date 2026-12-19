import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'dev.db'}")  # e.g. postgresql+psycopg://user:pass@host/db
STORAGE_DIR = Path(os.getenv("STORAGE_DIR", str(BASE_DIR / "storage")))
JWT_SECRET = os.getenv("JWT_SECRET") or secrets.token_urlsafe(48)  # set it explicitly, or tokens break on restart
JWT_TTL_MINUTES = int(os.getenv("JWT_TTL_MINUTES", "480"))
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")  # OpenAI-compatible base URL
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "")
OCR_TIMEOUT_SECONDS = int(os.getenv("OCR_TIMEOUT_SECONDS", "60"))
OCR_MAX_PAGES = int(os.getenv("OCR_MAX_PAGES", "20"))
REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
CELERY_EAGER = os.getenv("CELERY_EAGER", "0") == "1"
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
if ENVIRONMENT == "production" and not os.getenv("JWT_SECRET"):
    raise RuntimeError("JWT_SECRET must be set when ENVIRONMENT=production")
FILE_ENCRYPTION_KEY = os.getenv("FILE_ENCRYPTION_KEY", "")  # base64 of 32 random bytes
if ENVIRONMENT == "production" and not FILE_ENCRYPTION_KEY:
    raise RuntimeError("FILE_ENCRYPTION_KEY must be set when ENVIRONMENT=production")
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local")  # local | s3
S3_BUCKET = os.getenv("S3_BUCKET", "")
S3_PREFIX = os.getenv("S3_PREFIX", "documents/")
S3_ENDPOINT_URL = os.getenv("S3_ENDPOINT_URL", "")  # set for MinIO or another S3-compatible service
S3_REGION = os.getenv("S3_REGION", "")

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_FORMAT = os.getenv("LOG_FORMAT", "json" if ENVIRONMENT == "production" else "text")  # json | text
MALWARE_SCAN = os.getenv("MALWARE_SCAN", "required" if ENVIRONMENT == "production" else "off")  # off | required
if MALWARE_SCAN not in ("off", "required"):
    raise RuntimeError("MALWARE_SCAN must be 'off' or 'required'")
CLAMAV_HOST = os.getenv("CLAMAV_HOST", "127.0.0.1")
CLAMAV_PORT = int(os.getenv("CLAMAV_PORT", "3310"))
CLAMAV_TIMEOUT = float(os.getenv("CLAMAV_TIMEOUT", "30"))
RATE_LIMIT_BACKEND = os.getenv("RATE_LIMIT_BACKEND", "redis" if ENVIRONMENT == "production" else "memory")  # memory | redis
if RATE_LIMIT_BACKEND not in ("memory", "redis"):
    raise RuntimeError("RATE_LIMIT_BACKEND must be 'memory' or 'redis'")
PII_MASKING = os.getenv("PII_MASKING", "on") == "on"  # masks personal data in what the API returns
METRICS_TOKEN = os.getenv("METRICS_TOKEN", "")  # enables GET /metrics for operators; empty disables it
PUBLIC_APP_URL = os.getenv("PUBLIC_APP_URL", "http://localhost:5173")  # used in password-reset links
SMTP_HOST = os.getenv("SMTP_HOST", "")  # empty: reset e-mails can't be sent, and the server logs an error
SMTP_PORT = int(os.getenv("SMTP_PORT", "25"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "documents@localhost")
SMTP_STARTTLS = os.getenv("SMTP_STARTTLS", "1") == "1"
FILE_ENCRYPTION_KEYS = os.getenv("FILE_ENCRYPTION_KEYS", "")  # id:base64,id:base64 (first writes); see docs

AUTH_MODE = os.getenv("AUTH_MODE", "open")  # open: no sign-in, every request is the local administrator | accounts


def check_auth_mode(environment, mode):
    if mode not in ("open", "accounts"):
        raise RuntimeError("AUTH_MODE must be 'open' or 'accounts'")
    if mode == "open" and environment == "production":
        raise RuntimeError("AUTH_MODE=open is not allowed in production")


check_auth_mode(ENVIRONMENT, AUTH_MODE)
