"""
Admin check (app/dependencies.py) - until role based access:
ADMIN_USER_IDS not set = every signed in user is an admin, set = only
the listed users.
"""
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.dependencies import (
    ADMIN_USER_IDS_ENV,
    admin_user_ids,
    get_admin_user,
    get_current_user,
    get_is_admin,
    is_admin,
)


@pytest.fixture()
def admins(monkeypatch):
    def configure(value):
        if value is None:
            monkeypatch.delenv(ADMIN_USER_IDS_ENV, raising=False)
        else:
            monkeypatch.setenv(ADMIN_USER_IDS_ENV, value)
    return configure


# -----------------------------
# Configuration
# -----------------------------
@pytest.mark.parametrize("value", [None, "", "   "])
def test_not_configured_means_everyone(admins, value):
    admins(value)
    assert admin_user_ids() is None
    assert is_admin(1)
    assert is_admin(42)


def test_listed_users_only(admins):
    admins("1, 7,12")
    assert admin_user_ids() == {1, 7, 12}
    assert is_admin(1)
    assert is_admin("7")
    assert not is_admin(2)


def test_bad_ids_are_ignored(admins, caplog):
    admins("abc, 3,,")
    assert admin_user_ids() == {3}
    assert "'abc' is not a user id" in caplog.text


def test_only_bad_ids_means_no_admin(admins):
    """A broken setting never opens the admin rights to everyone."""
    admins("abc")
    assert admin_user_ids() == set()
    assert not is_admin(1)


@pytest.mark.parametrize("user_id", [None, "x"])
def test_user_id_that_is_not_a_number_is_no_admin(admins, user_id):
    admins("1")
    assert not is_admin(user_id)


# -----------------------------
# Dependencies
# -----------------------------
@pytest.fixture()
def api():
    app = FastAPI()

    @app.get("/admin-only")
    def admin_only(user_id=Depends(get_admin_user)):
        return {"user_id": user_id}

    @app.get("/flag")
    def flag(value: bool = Depends(get_is_admin)):
        return {"is_admin": value}

    app.dependency_overrides[get_current_user] = lambda: 1
    return TestClient(app)


def test_admin_passes(api, admins):
    admins("1")
    response = api.get("/admin-only")
    assert response.status_code == 200
    assert response.json() == {"user_id": 1}
    assert api.get("/flag").json() == {"is_admin": True}


def test_other_user_is_refused(api, admins):
    admins("2")
    response = api.get("/admin-only")
    assert response.status_code == 403
    assert response.json()["detail"] == "Only an admin can do this."
    assert api.get("/flag").json() == {"is_admin": False}


def test_not_signed_in_is_refused_before_the_admin_check(admins):
    """No token: 401/403 from the bearer check, never an admin."""
    admins(None)
    app = FastAPI()

    @app.get("/admin-only")
    def admin_only(user_id=Depends(get_admin_user)):
        return {"user_id": user_id}

    response = TestClient(app).get("/admin-only")
    assert response.status_code in (401, 403)


# -----------------------------
# Signed in user (the token the admin check builds on)
# -----------------------------
def test_signed_in_user_from_the_token():
    from fastapi.security import HTTPAuthorizationCredentials

    from app.auth import create_access_token

    token = create_access_token({"user_id": 7})
    assert get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)) == 7


@pytest.mark.parametrize("token", ["not-a-token", ""])
def test_bad_token_is_refused(token):
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    with pytest.raises(HTTPException) as error:
        get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
    assert error.value.status_code == 401
