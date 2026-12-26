"""Authentication, roles and the request context. Every data access goes through ``Ctx``."""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import Audit, AuthSession, Membership, User, Workspace, utcnow

ROLES = ("admin", "planner", "operator", "viewer", "presenter")
CAPS: dict[str, set[str]] = {
    "read": {"admin", "planner", "operator", "viewer", "presenter"},
    "ask": {"admin", "planner", "operator", "viewer", "presenter"},
    "edit": {"admin", "planner"},  # import, correct, assumptions, runs, drafts, actions
    "review": {"admin", "operator"},  # qualified operator sign-off
    "export_full": {"admin", "planner", "operator"},
    "admin": {"admin"},
}
REDACTED_ROLES = {"viewer", "presenter"}


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)).split("$")[2], digest)


def issue_token(db: Session, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    db.flush()
    db.add(AuthSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), user_id=user_id,
                       expires_at=utcnow() + timedelta(hours=get_settings().session_hours)))
    return token


@dataclass
class Principal:
    user: User
    token_hash: str


def current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in required")
    th = hashlib.sha256(authorization[7:].strip().encode()).hexdigest()
    sess = db.get(AuthSession, th)
    if sess is None or sess.expires_at < utcnow():
        raise HTTPException(401, "Session expired")
    user = db.get(User, sess.user_id)
    if user is None:
        raise HTTPException(401, "Sign in required")
    return Principal(user, th)


@dataclass
class Ctx:
    db: Session
    user: User
    ws: Workspace
    role: str
    presenter: bool  # redact sensitive detail at the API boundary

    def can(self, cap: str) -> bool:
        return self.role in CAPS[cap]

    def need(self, cap: str) -> None:
        if not self.can(cap):
            raise HTTPException(403, f"Your role ({self.role}) cannot do this")

    @property
    def redact(self) -> bool:
        return self.presenter or self.role in REDACTED_ROLES

    def audit(self, action: str, **detail) -> None:
        self.db.add(Audit(workspace_id=self.ws.id, user_id=self.user.id, action=action, detail=detail))


def workspace_ctx(ws_id: str, p: Principal = Depends(current_user), db: Session = Depends(get_db),
                  x_titan_view: str | None = Header(default=None)) -> Ctx:
    """Resolves the caller's membership. A workspace the caller is not a member of is indistinguishable
    from one that does not exist (404), so ids cannot be probed."""
    m = db.execute(select(Membership).where(Membership.user_id == p.user.id, Membership.workspace_id == ws_id)).scalar_one_or_none()
    ws = db.get(Workspace, ws_id) if m else None
    if m is None or ws is None:
        raise HTTPException(404, "Not found")
    return Ctx(db=db, user=p.user, ws=ws, role=m.role, presenter=(x_titan_view or "").lower() == "presenter")


# ---- log redaction --------------------------------------------------------------------------------
_SECRET = re.compile(r"(?i)((?:authorization\s*[=:]\s*)?bearer\s+[A-Za-z0-9._~+/\-]+=*|hf_[A-Za-z0-9]{8,}|gsk_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9\-]{8,}|"
                     r"(?:api[_-]?key|token|password|authorization|secret)\s*[=:]\s*\S+)")


def redact_text(text: str) -> str:
    return _SECRET.sub("[redacted]", text)


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = redact_text(record.msg)
            if isinstance(record.args, tuple):
                record.args = tuple(redact_text(a) if isinstance(a, str) else a for a in record.args)
        except Exception:  # pragma: no cover - never break logging
            pass
        return True


def install_log_redaction() -> None:
    f = RedactingFilter()
    for name in ("", "uvicorn", "uvicorn.access", "uvicorn.error", "titan"):
        lg = logging.getLogger(name)
        if not any(isinstance(x, RedactingFilter) for x in lg.filters):
            lg.addFilter(f)
