"""Authentication and role-based access (FR-9.x). bcrypt hashes, JWT bearer tokens with expiry."""
from datetime import datetime, timedelta, timezone
import bcrypt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from sqlalchemy.orm import Session
from . import config
from .db import get_db, User, Panel, UserPanelAccess

bearer = HTTPBearer(auto_error=False)


def hash_pw(p: str) -> str:
    return bcrypt.hashpw(p.encode(), bcrypt.gensalt()).decode()


def verify_pw(p: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(p.encode(), h.encode())
    except Exception:
        return False


def make_token(user: User) -> str:
    exp = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=config.TOKEN_MINUTES)
    return jwt.encode({"sub": str(user.user_id), "role": user.role, "exp": exp}, config.SECRET_KEY, algorithm="HS256")


def current_user(cred: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not cred:
        raise HTTPException(401, "Not authenticated")
    try:
        uid = int(jwt.decode(cred.credentials, config.SECRET_KEY, algorithms=["HS256"])["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(401, "Invalid or expired token")
    u = db.get(User, uid)
    if not u:
        raise HTTPException(401, "Unknown user")
    return u


def require_roles(*roles):
    def dep(u: User = Depends(current_user)):
        if u.role not in roles:
            raise HTTPException(403, f"Role '{u.role}' is not allowed to do this")
        return u
    return dep


def accessible_panel_ids(db: Session, u: User):
    if u.role == "admin":
        return [p.panel_id for p in db.query(Panel).all()]
    return [a.panel_id for a in db.query(UserPanelAccess).filter_by(user_id=u.user_id).all()]


def get_panel_or_error(db: Session, u: User, panel_id: int) -> Panel:
    """404 for unknown panel, 403 for another user's panel (FR-9.3, NFR-7)."""
    p = db.get(Panel, panel_id)
    if not p:
        raise HTTPException(404, "Unknown panel")
    if panel_id not in accessible_panel_ids(db, u):
        raise HTTPException(403, "You do not have access to this panel")
    return p
