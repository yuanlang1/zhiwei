from contextlib import contextmanager
from secrets import token_urlsafe
from time import time

from app.application.identity import hash_password
from app.domain.data import new_id
from app.error_codes import Code, ServiceError


def conflict(message):
    return ServiceError(Code.CONFLICT, message, status=409)


def missing():
    return ServiceError(Code.NOT_FOUND, "管理对象不存在。", status=404)


class AdminService:
    def __init__(self, store, health):
        self.store = store
        self.health = health

    def overview(self):
        with self.store.read() as db:
            return db.overview()

    def users(self, **filters):
        with self.store.read() as db:
            return db.users(**filters)

    def user(self, uid):
        rows = self.users(user_id=uid, offset=0, limit=1)["items"]
        if not rows:
            raise missing()
        return rows[0]

    def libraries(self, **filters):
        with self.store.read() as db:
            return db.libraries(**filters)

    def resources(self, **filters):
        with self.store.read() as db:
            return db.resources(**filters)

    def logs(self, **filters):
        with self.store.read() as db:
            return db.logs(**filters)

    @contextmanager
    def mutation(self, actor, action, kind, target_id):
        try:
            with self.store.write() as db:
                current = db.account(actor.user_id)
                if (
                    current.system_role != "admin"
                    or current.status != "active"
                    or current.must_change_password
                ):
                    raise ServiceError(Code.FORBIDDEN, "管理员权限已失效。", status=403)
                yield db
                db.log(actor.user_id, action, kind, target_id, "success")
        except ServiceError:
            with self.store.write() as db:
                db.log(actor.user_id, action, kind, target_id, "failed")
            raise

    def create_user(self, actor, username):
        temporary = token_urlsafe(15)
        password_hash = hash_password(temporary)
        uid = new_id()
        with self.mutation(actor, "创建用户", "user", uid) as db:
            if db.user(username):
                raise conflict("用户名已存在。")
            db.create_user(username, password_hash, temporary=True, user_id=uid)
        return {"id": uid, "temporary_password": temporary}

    def set_status(self, actor, uid, status):
        with self.mutation(
            actor, "禁用用户" if status == "disabled" else "启用用户", "user", uid
        ) as db:
            if not db.account(uid):
                raise missing()
            if uid == actor.user_id and status == "disabled":
                raise conflict("不能禁用自己的账号。")
            db.modify_user(uid, status=status)
            if status == "disabled":
                db.revoke_all(uid, int(time()))

    def set_role(self, actor, uid, role):
        with self.mutation(
            actor, "设为管理员" if role == "admin" else "取消管理员", "user", uid
        ) as db:
            user = db.account(uid)
            if not user:
                raise missing()
            if role == "user" and user.system_role == "admin" and not db.other_admin(uid):
                raise conflict("至少保留一名可用管理员。")
            if role == "admin" and (user.status != "active" or user.must_change_password):
                raise conflict("请先启用账号并让用户完成首次改密。")
            db.modify_user(uid, system_role=role)

    def reset_password(self, actor, uid):
        temporary = token_urlsafe(15)
        password_hash = hash_password(temporary)
        with self.mutation(actor, "重置密码", "user", uid) as db:
            if uid == actor.user_id:
                raise conflict("不能在后台重置自己的密码。")
            if not db.account(uid):
                raise missing()
            db.change_password(uid, password_hash, True, int(time()))
        return {"id": uid, "temporary_password": temporary}

    def moderate(self, actor, kb_id, status, reason):
        suspend = status == "suspended"
        with self.mutation(
            actor, "下架知识库" if suspend else "恢复共享资格", "knowledge_base", kb_id
        ) as db:
            library = db.library(kb_id)
            if not library or library.deleted_at:
                raise missing()
            if suspend and not reason:
                raise ServiceError(Code.INVALID_ARGUMENT, "请填写下架原因。")
            if library.moderation_status == status or (suspend and library.visibility != "public"):
                raise conflict("知识库状态已变化，请刷新后重试。")
            db.update_knowledge_base(
                kb_id,
                {
                    "moderation_status": status,
                    "visibility": "private",
                    "suspended_reason": reason if suspend else None,
                },
            )

    def retry(self, actor, job_id):
        with self.mutation(actor, "重试失败任务", "job", job_id) as db:
            queued_id = db.retry(job_id, actor.user_id)
            if not queued_id:
                raise conflict("仅可重试有效账号下最新的失败任务，请刷新后重试。")
            return {"id": queued_id}
