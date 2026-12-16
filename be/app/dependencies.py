import logging
import os

from fastapi import Depends, HTTPException, Header
from jose import jwt
from app.auth import SECRET_KEY, ALGORITHM
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

logger = logging.getLogger(__name__)

security = HTTPBearer()
def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        token = credentials.credentials
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload["user_id"]
    except:
        raise HTTPException(status_code=401, detail="Unauthorized")
# -----------------------------
# Admin (until role based access)
# -----------------------------
# Comma separated user ids, e.g. ADMIN_USER_IDS=1,4
#   not set / empty -> every signed in user is an admin (local setup)
#   set             -> only these users (ids that are not numbers are
#                      ignored - a list of only bad ids means no admin)
# Role based access replaces is_admin() - the routes keep using
# get_admin_user / get_is_admin.
ADMIN_USER_IDS_ENV = "ADMIN_USER_IDS"


def admin_user_ids() -> set[int] | None:
    """Ids of the admins, None when not configured (everyone is an admin)."""
    value = os.getenv(ADMIN_USER_IDS_ENV, "").strip()
    if not value:
        return None

    ids = set()
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.add(int(part))
        except ValueError:
            logger.warning("%s: '%s' is not a user id - ignored", ADMIN_USER_IDS_ENV, part)
    return ids


def is_admin(user_id) -> bool:
    ids = admin_user_ids()
    if ids is None:
        return True
    try:
        return int(user_id) in ids
    except (TypeError, ValueError):
        return False


def get_is_admin(user_id=Depends(get_current_user)) -> bool:
    """The signed in user is an admin (for routes open to everyone)."""
    return is_admin(user_id)


def get_admin_user(user_id=Depends(get_current_user)):
    """The signed in user - refused (403) unless an admin."""
    if not is_admin(user_id):
        raise HTTPException(status_code=403, detail="Only an admin can do this.")
    return user_id
