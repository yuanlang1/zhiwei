from hashlib import sha256
from secrets import token_urlsafe
from threading import Lock
from time import time

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.domain.access import Actor, require_role
from app.error_codes import Code, ServiceError

COOKIE_NAME = "zhiwei_session"
SESSION_SECONDS = 12 * 60 * 60
_hasher = PasswordHasher()


def _token_hash(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def actor_for(user):
    return Actor(user.id, user.username, user.system_role, user.must_change_password)


def hash_password(password):
    return _hasher.hash(password)


def unauthenticated():
    return ServiceError(Code.UNAUTHENTICATED, "请登录后继续。", status=401)


class IdentityService:
    def __init__(self, store):
        self.store = store
        self._attempts = {}
        self._attempt_window = 0
        self._attempt_lock = Lock()

    def create_user(self, username: str, password: str, *, system_role="user") -> str:
        username = username.strip()
        if not 1 <= len(username) <= 64 or not 8 <= len(password) <= 128:
            raise ServiceError(Code.INVALID_ARGUMENT, "用户名需 1–64 字符，密码需 8–128 字符。")
        password_hash = hash_password(password)
        with self.store.write() as db:
            if db.user(username):
                raise ServiceError(Code.CONFLICT, "用户名已存在。", status=409)
            return db.create_user(username, password_hash, system_role=system_role)

    def login(self, username: str, password: str, origin_ip: str = "") -> tuple[str, Actor]:
        username = username.strip()
        key = origin_ip, username
        with self._attempt_lock:
            window = int(time()) // 300
            if window != self._attempt_window:
                self._attempts.clear()
                self._attempt_window = window
            count = self._attempts.get(key, 0)
            if count >= 5:
                raise ServiceError(Code.RATE_LIMITED, "尝试次数过多，请稍后登录。", status=429)
            self._attempts[key] = count + 1
        with self.store.read() as db:
            user = db.user(username)
        try:
            if user and user.status == "active" and _hasher.verify(user.password_hash, password):
                token = token_urlsafe(32)
                with self.store.write() as db:
                    current = db.user(username)
                    if current.status != "active" or current.password_hash != user.password_hash:
                        raise unauthenticated()
                    db.create_session(user.id, _token_hash(token), int(time()) + SESSION_SECONDS)
                with self._attempt_lock:
                    self._attempts.pop(key, None)
                return token, actor_for(current)
        except VerifyMismatchError:
            pass
        raise ServiceError(Code.UNAUTHENTICATED, "用户名或密码错误。", status=401)

    def authenticate(self, token: str | None) -> Actor:
        if token:
            with self.store.read() as db:
                user = db.session_user(_token_hash(token), int(time()))
                if user:
                    return actor_for(user)
        raise unauthenticated()

    def change_temporary_password(self, token, password):
        password_hash = hash_password(password)
        with self.store.write() as db:
            user = db.session_user(_token_hash(token), int(time()))
            if not user or not user.must_change_password:
                raise ServiceError(Code.FORBIDDEN, "当前账号无需修改临时密码。", status=403)
            try:
                _hasher.verify(user.password_hash, password)
            except VerifyMismatchError:
                db.change_password(user.id, password_hash, False, int(time()))
                return
            raise ServiceError(Code.INVALID_ARGUMENT, "新密码不能与临时密码相同。")

    def logout(self, token: str) -> None:
        with self.store.write() as db:
            db.revoke_session(_token_hash(token), int(time()))

    def knowledge_bases(self, actor: Actor) -> list[dict]:
        with self.store.read() as db:
            return db.knowledge_bases(actor.user_id)

    def knowledge_base(self, actor: Actor, kb_id: str) -> dict:
        with self.store.read() as db:
            items = db.knowledge_bases(actor.user_id, kb_id)
            if not items:
                raise ServiceError(Code.NOT_FOUND, "知识库不存在或已停止共享。", status=404)
            return items[0]

    def create_knowledge_base(self, actor: Actor, name: str, visibility: str) -> dict:
        with self.store.write() as db:
            if not db.active_user(actor.user_id):
                raise unauthenticated()
            if db.library_named(actor.user_id, name):
                raise ServiceError(Code.CONFLICT, "已有同名知识库，请更换名称。", status=409)
            kb_id = db.create_knowledge_base(actor.user_id, name, visibility)
            return db.knowledge_bases(actor.user_id, kb_id)[0]

    def update_knowledge_base(self, actor: Actor, kb_id: str, changes: dict) -> dict:
        with self.store.write() as db:
            if not db.active_user(actor.user_id):
                raise unauthenticated()
            require_role(db.role(kb_id, actor.user_id), "owner")
            if "name" in changes and db.library_named(actor.user_id, changes["name"]) not in (
                None,
                kb_id,
            ):
                raise ServiceError(Code.CONFLICT, "已有同名知识库，请更换名称。", status=409)
            if changes.get("visibility") == "public" and not db.can_publish(kb_id):
                raise ServiceError(
                    Code.FORBIDDEN, "知识库已下架，恢复共享资格后才能公开。", status=403
                )
            db.update_knowledge_base(kb_id, changes)
            return db.knowledge_bases(actor.user_id, kb_id)[0]
