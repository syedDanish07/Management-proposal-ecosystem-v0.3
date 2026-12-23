"""Company A — Management Proposal Ecosystem: authentication and authorization helpers."""
import hashlib
import hmac
import secrets
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from fastapi import Request, HTTPException
from app.config import settings

COOKIE = "mpe_session"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600_000)
    return hmac.compare_digest(dk.hex(), digest)


def serializer():
    return URLSafeTimedSerializer(settings.SECRET_KEY)


def make_session_cookie(uid):
    csrf = secrets.token_urlsafe(24)
    token = serializer().dumps({"uid": uid, "csrf": csrf})
    return token, csrf


def read_session(request: Request):
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    try:
        return serializer().loads(token, max_age=settings.SESSION_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None


def get_current_user(request: Request, conn):
    sess = read_session(request)
    if not sess or sess.get("uid") is None:
        return None
    row = conn.execute("SELECT * FROM users WHERE id = ? AND active = 1", (sess["uid"],)).fetchone()
    return dict(row) if row else None


def require_role(user, roles):
    if not user:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="Forbidden: insufficient role permissions")
    return user


def check_csrf(request: Request, form_token: str):
    sess = read_session(request)
    if not sess or not form_token or not hmac.compare_digest(sess.get("csrf", ""), form_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")
