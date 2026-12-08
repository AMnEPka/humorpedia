"""Password sign-in and session endpoints for staff accounts."""

from datetime import datetime, timezone

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, Request

from models.user import TokenResponse, UserLogin
from utils.auth import (
    STAFF_ROLES,
    create_token,
    extract_bearer_token,
    is_active_staff,
    require_staff,
    verify_token_with_grace,
)
from utils.database import get_db
from utils.rate_limit import limiter


router = APIRouter(prefix="/auth", tags=["auth"])


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


def _staff_details(user: dict) -> dict:
    return {
        "id": user["_id"],
        "username": user["username"],
        "email": user.get("email"),
        "role": user["role"],
        "profile": user.get("profile", {}),
    }


def _staff_session(user: dict) -> TokenResponse:
    token, expires_in = create_token(user["_id"], user["role"])
    return TokenResponse(access_token=token, expires_in=expires_in, user=_staff_details(user))


def _require_available_staff(user: dict) -> None:
    if user.get("banned"):
        raise HTTPException(status_code=403, detail="Аккаунт заблокирован")
    if not is_active_staff(user):
        raise HTTPException(status_code=403, detail="Аккаунт недоступен")


@router.post("/login", response_model=TokenResponse)
@limiter.limit("20/minute")
async def login(request: Request, data: UserLogin):
    db = await get_db()
    user = await db.users.find_one({"email": data.email})
    if (
        not user
        or user.get("role") not in STAFF_ROLES
        or not user.get("password_hash")
        or not verify_password(data.password, user["password_hash"])
    ):
        raise HTTPException(status_code=401, detail="Неверный email или пароль")

    _require_available_staff(user)
    await db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"last_login_at": datetime.now(timezone.utc).isoformat()}},
    )
    return _staff_session(user)


@router.get("/me")
async def get_me(user: dict = Depends(require_staff)):
    return {**_staff_details(user), "stats": user.get("stats", {})}


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(request: Request):
    """Refresh staff JWT, including recently expired sessions."""
    old_token = extract_bearer_token(request)
    if not old_token:
        raise HTTPException(status_code=401, detail="Токен не предоставлен")

    payload = verify_token_with_grace(old_token)
    if not payload or not payload.get("sub") or payload.get("role") not in STAFF_ROLES:
        raise HTTPException(status_code=401, detail="Токен невалиден или истёк")

    user = await (await get_db()).users.find_one({"_id": payload["sub"]})
    if not user:
        raise HTTPException(status_code=401, detail="Пользователь не найден")

    _require_available_staff(user)
    return _staff_session(user)


@router.post("/logout", dependencies=[Depends(require_staff)])
async def logout():
    """Confirm client-side sign-out. The client discards its JWT."""
    return {"message": "Выход выполнен"}
