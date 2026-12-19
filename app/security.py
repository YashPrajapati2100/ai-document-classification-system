import datetime as dt
import hashlib
import hmac
import secrets

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import config
from app.models import User, get_db
from app.ratelimit import store
from app.tenancy import apply_tenant
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

LOCAL_EMAIL = "local@localhost"


def local_user(db) -> User:
    """The one administrator of open mode. Its organization is created on first use."""
    user = db.scalar(select(User).where(User.email == LOCAL_EMAIL))
    if user is None:
        from app.services import create_organization  # late import: services imports this module
        try:
            _, user = create_organization(db, "Local organization", LOCAL_EMAIL, secrets.token_urlsafe(24))
            db.commit()
        except IntegrityError:  # another request created it first
            db.rollback()
            user = db.scalar(select(User).where(User.email == LOCAL_EMAIL))
    return user


def accounts_only():
    """Sign-in endpoints exist only in accounts mode."""
    if config.AUTH_MODE == "open":
        raise HTTPException(404, "Not found")

ROLES = {"org_admin", "document_manager", "reviewer"}
SESSION_COOKIE = "dcc_session"  # httpOnly: scripts in the page can't read it
CSRF_COOKIE = "dcc_csrf"  # readable by the page, so it can echo it back in a header
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
PERMS = {
    "manage_users": {"org_admin"},
    "manage_categories": {"org_admin"},
    "upload": {"org_admin", "document_manager"},
    "review": {"org_admin", "document_manager", "reviewer"},
    "analytics": {"org_admin", "document_manager"},
    "train": {"org_admin"},
}
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 10
_hasher = PasswordHasher()  # Argon2id with the library's defaults
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def _legacy_pbkdf2_ok(password: str, stored: str) -> bool:
    """Verify PBKDF2-SHA256 hashes written by earlier versions."""
    try:
        _, iterations, salt, digest = stored.split("$")
        test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    except ValueError:
        return False
    return hmac.compare_digest(test.hex(), digest)


def verify_password(password: str, stored: str) -> bool:
    if stored.startswith("$argon2"):
        try:
            return _hasher.verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False
    return _legacy_pbkdf2_ok(password, stored)


def needs_rehash(stored: str) -> bool:
    return not stored.startswith("$argon2") or _hasher.check_needs_rehash(stored)


LOGIN_NAMESPACE = "login-failures:"


def login_blocked(key: str) -> bool:
    return store().get(LOGIN_NAMESPACE + key) >= LOGIN_MAX_FAILURES


def record_login_failure(key: str) -> None:
    store().incr(LOGIN_NAMESPACE + key, LOGIN_WINDOW_SECONDS)


def clear_login_failures(key: str) -> None:
    store().delete(LOGIN_NAMESPACE + key)


def make_token(user: User) -> str:
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=config.JWT_TTL_MINUTES)
    claims = {"sub": str(user.id), "tid": user.tenant_id, "sv": user.session_version, "exp": exp}
    return jwt.encode(claims, config.JWT_SECRET, algorithm="HS256")


def _cookie_secure() -> bool:
    return config.ENVIRONMENT == "production"


def start_session(response, user: User) -> str:
    """Set the session cookie (httpOnly) and the CSRF cookie. Returns the token for API clients that want it."""
    token = make_token(user)
    max_age = config.JWT_TTL_MINUTES * 60
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, httponly=True, secure=_cookie_secure(),
                        samesite="lax", path="/")
    response.set_cookie(CSRF_COOKIE, secrets.token_urlsafe(32), max_age=max_age, httponly=False,
                        secure=_cookie_secure(), samesite="lax", path="/")
    return token


def end_session(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 db: Session = Depends(get_db)) -> User:
    """Authenticate by bearer token (API clients) or by the session cookie (the browser app).

    A cookie-authenticated change must echo the CSRF cookie in the X-CSRF-Token header. Browsers never send that
    header on a cross-site request, so a forged form can't complete the change. Bearer tokens are exempt because
    a page can't attach them automatically."""
    if config.AUTH_MODE == "open":
        user = local_user(db)
        apply_tenant(db, user.tenant_id)
        return user
    token = creds.credentials if creds is not None else request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "Not authenticated")
    if creds is None and request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        expected = request.cookies.get(CSRF_COOKIE, "")
        if not expected or not hmac.compare_digest(sent, expected):
            raise HTTPException(403, "CSRF check failed")
    try:
        claims = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    user = db.get(User, int(claims["sub"]))
    if user is None or user.tenant_id != claims["tid"] or not user.is_active:
        raise HTTPException(401, "Invalid token")
    apply_tenant(db, user.tenant_id)  # from here on, the database limits this request to the tenant's documents
    if claims.get("sv", 0) != user.session_version:
        raise HTTPException(401, "This session has ended. Sign in again.")
    return user


def require(permission: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in PERMS[permission]:
            raise HTTPException(403, "Your role can't do this")
        return user
    return check
