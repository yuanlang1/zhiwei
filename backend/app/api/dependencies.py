from fastapi import Depends, Request
from fastapi.security import APIKeyCookie

from app.application.identity import COOKIE_NAME
from app.error_codes import Code, ServiceError

session_cookie = APIKeyCookie(name=COOKIE_NAME, scheme_name="SessionCookie", auto_error=False)


def runtime(request: Request):
    return request.app.state.runtime


def check_origin(method: str, origin: str | None, allowed: list[str]) -> None:
    if method not in ("GET", "HEAD", "OPTIONS") and origin not in allowed:
        raise ServiceError(Code.FORBIDDEN, "请求来源不受信任。", status=403)


def session_actor(request: Request, token: str | None = Depends(session_cookie)):
    services = runtime(request)
    actor = services.identity.authenticate(token)
    check_origin(request.method, request.headers.get("origin"), services.settings.cors_origins)
    return actor


def current_actor(actor=Depends(session_actor)):
    if actor.must_change_password:
        raise ServiceError(Code.FORBIDDEN, "请先修改临时密码。", status=403)
    return actor


def admin_actor(actor=Depends(current_actor)):
    if actor.system_role != "admin":
        raise ServiceError(Code.FORBIDDEN, "此操作需要管理员权限。", status=403)
    return actor
