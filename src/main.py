import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sse_starlette.sse import EventSourceResponse

from src.admin import router as admin_router
from src.auth import AuthInfo, AuthMiddleware
from src.channel_manager import ChannelManager
from src.config import load_config
from src.model_fetcher import ModelFetcher
from src.models import ChatCompletionRequest, ModelInfo, ModelList
from src.proxy import GatewayError, Proxy
from src.rate_limiter import RateLimiter
from src.store import UsageStore

logger = logging.getLogger("llm-gateway")

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


async def _seed_admin(store: UsageStore) -> None:
    users = await store.list_users()
    if users:
        return
    admin = await store.create_user("admin", "admin")
    key_info = await store.create_api_key(
        user_id=admin["id"],
        name="default-admin",
        model_allowlist=[],
        rate_limit_rpm=0,
        quota_limit=0,
    )
    import sys
    msg = (
        "\n" + "=" * 60 + "\n"
        "  首次启动 — 管理员 API 密钥已创建\n"
        f"  密钥: {key_info['full_key']}\n"
        "  请妥善保管此密钥 — 之后不再显示！\n"
        + "=" * 60 + "\n"
    )
    print(msg, flush=True)
    # Also write to a file for scripting
    with open("/tmp/admin-key.txt", "w") as f:
        f.write(key_info["full_key"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.config = load_config()
    app.state.store = UsageStore()
    app.state.channel_manager = ChannelManager(app.state.config)
    app.state.rate_limiter = RateLimiter()
    app.state.proxy = Proxy(app.state.channel_manager, app.state.config.routing.retry_count)

    await _seed_admin(app.state.store)

    fetcher = ModelFetcher(
        app.state.channel_manager,
        interval=app.state.config.routing.model_refresh_interval,
    )
    if app.state.config.routing.auto_fetch_models:
        await fetcher.start()

    yield

    await fetcher.stop()
    await app.state.proxy.close()
    await app.state.store.close()


app = FastAPI(title="LLM Gateway", version="0.2.0", lifespan=lifespan)

# Auth middleware (store resolved from request.app.state at runtime)
app.add_middleware(
    AuthMiddleware,
    skip_paths={"/", "/admin", "/health", "/v1/models", "/docs", "/openapi.json", "/redoc"},
)

# Admin routes
app.include_router(admin_router)


@app.exception_handler(GatewayError)
async def gateway_error_handler(request: Request, exc: GatewayError):
    return JSONResponse(
        status_code=exc.status,
        content={"error": {"message": exc.message, "type": "gateway_error"}},
    )


def _get_auth(request: Request) -> AuthInfo:
    auth = getattr(request.state, "auth", None)
    if auth is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return auth


def _get_store(request: Request) -> UsageStore:
    return request.app.state.store


# ---- Chat Completions ----

@app.post("/v1/chat/completions")
async def chat_completions(
    payload: ChatCompletionRequest,
    http_request: Request,
    http_response: Response,
):
    request_id = f"req_{uuid.uuid4().hex[:12]}"
    http_response.headers["X-Request-ID"] = request_id
    auth = _get_auth(http_request)
    store = _get_store(http_request)
    limiter: RateLimiter = http_request.app.state.rate_limiter
    proxy: Proxy = http_request.app.state.proxy

    # Rate limit
    if not limiter.check(auth.key_id, auth.rate_limit_rpm):
        await _log(store, auth, payload, request_id, "", "error", 0, 0, 0, "Rate limit exceeded")
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"X-Request-ID": request_id},
        )

    # Model permission
    if auth.model_allowlist and payload.model not in auth.model_allowlist:
        error = f"Model '{payload.model}' is not allowed for this API key"
        await _log(store, auth, payload, request_id, "", "error", 0, 0, 0, error)
        raise HTTPException(
            status_code=403,
            detail=error,
            headers={"X-Request-ID": request_id},
        )

    # Quota check
    if not await store.check_quota(auth.key_id):
        await _log(store, auth, payload, request_id, "", "error", 0, 0, 0, "Quota exceeded")
        raise HTTPException(
            status_code=429,
            detail="Quota exceeded",
            headers={"X-Request-ID": request_id},
        )

    if payload.stream:
        return EventSourceResponse(
            _stream_handler(payload, proxy, store, auth, request_id),
            headers={"X-Request-ID": request_id},
        )

    t0 = time.monotonic()
    try:
        response, provider = await proxy.chat_completion(payload)
    except GatewayError as e:
        await _log(
            store,
            auth,
            payload,
            request_id,
            e.provider,
            "error",
            0,
            0,
            time.monotonic() - t0,
            e.message,
        )
        raise HTTPException(
            status_code=e.status,
            detail=e.message,
            headers={"X-Request-ID": request_id},
        )

    elapsed = time.monotonic() - t0
    tokens = response.usage.total_tokens
    await store.deduct_quota(auth.key_id, tokens)
    await _log(
        store, auth, payload, request_id, provider, "success",
        response.usage.prompt_tokens, response.usage.completion_tokens, elapsed,
    )
    return response


async def _stream_handler(payload, proxy, store, auth, request_id):
    t0 = time.monotonic()
    error_msg = None
    provider = ""
    status = "success"

    def _set_provider(selected_provider: str) -> None:
        nonlocal provider
        provider = selected_provider

    try:
        async for chunk in proxy.chat_completion_stream(payload, on_provider=_set_provider):
            yield chunk
    except GatewayError as e:
        error_msg = e.message
        provider = e.provider or provider
        status = "error"
        yield f"data: {json.dumps({'error': {'message': e.message, 'type': 'gateway_error'}})}\n\n"
        yield "data: [DONE]\n\n"
    except Exception as e:
        error_msg = str(e)
        status = "error"
        yield f"data: {json.dumps({'error': {'message': str(e), 'type': 'gateway_error'}})}\n\n"
        yield "data: [DONE]\n\n"

    elapsed = time.monotonic() - t0
    await _log(store, auth, payload, request_id, provider, status, 0, 0, elapsed, error_msg)


async def _log(
    store,
    auth,
    payload,
    request_id,
    provider,
    status,
    prompt_tokens,
    completion_tokens,
    elapsed,
    error=None,
):
    await store.log_request(
        request_id=request_id,
        api_key_id=auth.key_id,
        user_id=auth.user_id,
        provider=provider,
        model=payload.model,
        stream=payload.stream,
        status=status,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=elapsed * 1000,
        error=error,
    )


# ---- Models (no auth for client compatibility) ----

@app.get("/v1/models")
async def list_models(request: Request):
    proxy: Proxy = request.app.state.proxy
    models = [
        ModelInfo(id=model, created=int(time.time()), owned_by=provider)
        for provider, model in proxy.channel_manager.get_all_models()
    ]
    return ModelList(data=models)


# ---- Health (no auth) ----

@app.get("/health")
async def health(request: Request):
    proxy: Proxy = request.app.state.proxy
    store: UsageStore = request.app.state.store
    return {
        "status": "ok",
        "channels": proxy.channel_manager.stats(),
        "users": len(await store.list_users()),
    }


# ---- User-facing stats ----

@app.get("/stats")
async def stats(request: Request):
    auth = _get_auth(request)
    store = _get_store(request)
    return {"data": await store.get_stats(user_id=auth.user_id)}


# ---- Frontend ----

static_dir = BASE_DIR / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/")
@app.get("/admin")
async def admin_page(request: Request):
    return templates.TemplateResponse(request=request, name="admin.html")


if __name__ == "__main__":
    config = load_config()
    uvicorn.run(
        "src.main:app",
        host=config.server.host,
        port=config.server.port,
        reload=True,
    )
