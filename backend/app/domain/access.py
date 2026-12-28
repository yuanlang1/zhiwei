from dataclasses import dataclass

from app.error_codes import Code, ServiceError


@dataclass(frozen=True)
class Actor:
    user_id: str
    username: str
    system_role: str = "user"
    must_change_password: bool = False


def require_role(role: str | None, *allowed: str) -> None:
    if role is None:
        raise ServiceError(Code.NOT_FOUND, "资源不存在。", status=404)
    if allowed and role not in allowed:
        raise ServiceError(Code.FORBIDDEN, "当前角色没有执行此操作的权限。", status=403)
