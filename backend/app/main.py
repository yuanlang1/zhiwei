import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from app.api.admin import router as admin_router
from app.api.conversations import router as conversations_router
from app.api.documents import router
from app.api.identity import router as identity_router
from app.api.resp import ServiceResponse, error_models
from app.config import Settings, get_settings
from app.error_codes import RETRYABLE_HTTP_STATUSES, Code, ServiceError, StorageFailure
from app.runtime import Runtime, get_runtime

logger = logging.getLogger(__name__)


def error_response(code: int, message: str, status: int, other: dict | None = None):
    other = {**(other or {}), "retryable": status in RETRYABLE_HTTP_STATUSES}
    return JSONResponse(
        status_code=status,
        content=ServiceResponse.build_error_response(code, message, other=other).model_dump(
            mode="json"
        ),
    )


def create_app(settings: Settings | None = None, services: Runtime | None = None) -> FastAPI:
    shared_runtime = settings is None and services is None
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application):
        owned = services or (get_runtime() if shared_runtime else Runtime(settings))
        application.state.runtime = owned
        await run_in_threadpool(owned.conversations.recover)
        try:
            yield
        finally:
            await run_in_threadpool(owned.close)
            if shared_runtime:
                get_runtime.cache_clear()

    application = FastAPI(
        title="知微个人知识库 API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_credentials=True,
        allow_headers=["*"],
    )
    for api_router in (router, identity_router, conversations_router, admin_router):
        application.include_router(api_router, responses=error_models(401, 403, 404, 422, 500))

    @application.get("/health", include_in_schema=False)
    def health():
        return {"status": "ok"}

    @application.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError):
        return error_response(exc.code, exc.message, exc.status, exc.other)

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(part) for part in err["loc"]), "message": err["msg"]}
            for err in exc.errors()
        ]
        ask = request.method == "POST" and request.url.path.endswith(("/messages", "/messages/stream"))
        return error_response(
            Code.INVALID_ARGUMENT, "请求参数不正确。", 400 if ask else 422, {"details": details}
        )

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        if request.url.path.startswith("/api/"):
            return error_response(
                Code.INVALID_ARGUMENT, "请求路径、方法或内容不正确。", exc.status_code
            )
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.error("Request failed", exc_info=exc)
        if not request.url.path.startswith("/api/"):
            return JSONResponse(status_code=500, content={"detail": "Internal server error"})
        code = (
            Code.STORAGE_ERROR
            if isinstance(exc, (OSError, SQLAlchemyError, StorageFailure))
            else Code.INTERNAL_ERROR
        )
        return error_response(code, "服务处理失败，请稍后重试。", 500)

    return application


app = create_app()
