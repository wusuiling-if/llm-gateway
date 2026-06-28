import json as _json
from dataclasses import dataclass
from typing import Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from src.store import hash_key


@dataclass
class AuthInfo:
    key_id: int
    user_id: int
    username: str
    role: str
    key_prefix: str
    model_allowlist: list[str]
    rate_limit_rpm: int


class AuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, skip_paths: Optional[set] = None):
        super().__init__(app)
        self.skip_paths = skip_paths or {"/health", "/v1/models", "/docs", "/openapi.json", "/redoc"}

    async def dispatch(self, request: Request, call_next):
        if request.url.path in self.skip_paths:
            # Admin routes check auth internally with _require_admin
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"error": {"message": "Missing or invalid Authorization header", "type": "auth_error"}},
            )

        token = auth_header[7:].strip()
        if not token:
            return JSONResponse(
                status_code=401,
                content={"error": {"message": "Empty API key", "type": "auth_error"}},
            )

        store = request.app.state.store
        key_data = await store.get_api_key_by_hash(hash_key(token))
        if not key_data:
            return JSONResponse(
                status_code=401,
                content={"error": {"message": "Invalid API key", "type": "auth_error"}},
            )

        if not key_data.get("is_active"):
            return JSONResponse(
                status_code=403,
                content={"error": {"message": "API key is disabled", "type": "auth_error"}},
            )

        allowlist = _json.loads(key_data.get("model_allowlist", "[]"))

        request.state.auth = AuthInfo(
            key_id=key_data["id"],
            user_id=key_data["user_id"],
            username=key_data["username"],
            role=key_data["role"],
            key_prefix=key_data["key_prefix"],
            model_allowlist=allowlist,
            rate_limit_rpm=key_data["rate_limit_rpm"],
        )

        return await call_next(request)
