from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel


def _get_store(request: Request):
    return request.app.state.store


def _require_admin(request: Request):
    auth = getattr(request.state, "auth", None)
    if auth is None or auth.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")


class CreateUserRequest(BaseModel):
    username: str
    role: str = "user"


class CreateKeyRequest(BaseModel):
    user_id: int
    name: str = ""
    model_allowlist: list[str] = []
    rate_limit_rpm: int = 60
    quota_limit: int = 0


class UpdateKeyRequest(BaseModel):
    name: Optional[str] = None
    model_allowlist: Optional[list[str]] = None
    rate_limit_rpm: Optional[int] = None
    quota_limit: Optional[int] = None
    is_active: Optional[bool] = None


router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/users")
async def create_user(body: CreateUserRequest, request: Request):
    _require_admin(request)
    store = _get_store(request)
    try:
        return await store.create_user(body.username, body.role)
    except Exception:
        raise HTTPException(status_code=409, detail=f"User '{body.username}' already exists")


@router.get("/users")
async def list_users(request: Request):
    _require_admin(request)
    store = _get_store(request)
    return {"data": await store.list_users()}


@router.delete("/users/{user_id}")
async def delete_user(user_id: int, request: Request):
    _require_admin(request)
    store = _get_store(request)
    ok = await store.delete_user(user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="User not found")
    return {"status": "deleted"}


@router.post("/keys")
async def create_key(body: CreateKeyRequest, request: Request):
    _require_admin(request)
    store = _get_store(request)
    user = await store.get_user(body.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    key_info = await store.create_api_key(
        user_id=body.user_id,
        name=body.name,
        model_allowlist=body.model_allowlist,
        rate_limit_rpm=body.rate_limit_rpm,
        quota_limit=body.quota_limit,
    )
    return {
        "key": key_info["full_key"],
        "prefix": key_info["prefix"],
        "name": body.name,
        "warning": "Store this key now — it will not be shown again.",
    }


@router.get("/keys")
async def list_keys(request: Request, user_id: Optional[int] = None):
    _require_admin(request)
    store = _get_store(request)
    return {"data": await store.list_api_keys(user_id=user_id)}


@router.patch("/keys/{key_id}")
async def update_key(key_id: int, body: UpdateKeyRequest, request: Request):
    _require_admin(request)
    store = _get_store(request)
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    ok = await store.update_api_key(key_id, **updates)
    if not ok:
        raise HTTPException(status_code=404, detail="Key not found or no valid fields")
    return {"status": "updated"}


@router.delete("/keys/{key_id}")
async def delete_key(key_id: int, request: Request):
    _require_admin(request)
    store = _get_store(request)
    ok = await store.delete_api_key(key_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Key not found")
    return {"status": "deleted"}


@router.post("/keys/{key_id}/reset-quota")
async def reset_quota(key_id: int, request: Request):
    _require_admin(request)
    store = _get_store(request)
    await store.reset_quota(key_id)
    return {"status": "quota reset"}


@router.get("/usage/{user_id}")
async def user_usage(user_id: int, request: Request, hours: int = 24):
    _require_admin(request)
    store = _get_store(request)
    return {"data": await store.get_user_usage(user_id, hours=hours)}


@router.get("/usage")
async def global_usage(request: Request, hours: int = 24):
    _require_admin(request)
    store = _get_store(request)
    return {"data": await store.get_stats(hours=hours)}
