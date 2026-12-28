from dataclasses import dataclass

from sqlalchemy import func, select, update

from app.domain.data import utc_now
from app.infrastructure.db.models import AuthSession, Document, KnowledgeBase, Membership, User
from app.infrastructure.db.repositories import library_role, record, role_for


@dataclass
class IdentityRepository:
    db: object

    def user(self, username):
        return record(self.db.scalar(select(User).where(User.username == username)))

    def create_user(
        self, username, password_hash, *, system_role="user", temporary=False, user_id=None
    ):
        user = User(
            id=user_id,
            username=username,
            password_hash=password_hash,
            system_role=system_role,
            must_change_password=temporary,
        )
        self.db.add(user)
        self.db.flush()
        return self.create_knowledge_base(user.id, "我的知识库", "private")

    def create_knowledge_base(self, user_id, name, visibility):
        kb = KnowledgeBase(owner_id=user_id, name=name, visibility=visibility)
        self.db.add(kb)
        self.db.flush()
        self.db.add(Membership(knowledge_base_id=kb.id, user_id=user_id, role="owner"))
        return kb.id

    def create_session(self, user_id, token_hash, expires_at):
        self.db.execute(update(User).where(User.id == user_id).values(last_login_at=utc_now()))
        self.db.add(AuthSession(user_id=user_id, token_hash=token_hash, expires_at=expires_at))

    def session_user(self, token_hash, now):
        row = self.db.scalar(
            select(User)
            .join(AuthSession, AuthSession.user_id == User.id)
            .where(
                AuthSession.token_hash == token_hash,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
                User.status == "active",
            )
        )
        return record(row)

    def revoke_all(self, user_id, now):
        self.db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    def change_password(self, user_id, password_hash, temporary, now):
        self.db.execute(
            update(User)
            .where(User.id == user_id)
            .values(password_hash=password_hash, must_change_password=temporary)
        )
        self.revoke_all(user_id, now)

    def active_user(self, uid):
        user = self.db.get(User, uid)
        return user.status == "active" and not user.must_change_password

    def can_publish(self, kb_id):
        return self.db.get(KnowledgeBase, kb_id).moderation_status == "active"

    def revoke_session(self, token_hash, now):
        self.db.execute(
            update(AuthSession).where(AuthSession.token_hash == token_hash).values(revoked_at=now)
        )

    def knowledge_bases(self, user_id, kb_id=None):
        role = library_role(user_id)
        query = (
            select(
                KnowledgeBase.id,
                KnowledgeBase.name,
                KnowledgeBase.visibility,
                KnowledgeBase.moderation_status,
                KnowledgeBase.suspended_reason,
                User.username.label("owner_name"),
                role.label("role"),
                func.count(Document.id).label("document_count"),
                func.count(Document.id).filter(Document.status == "ready").label("ready_count"),
            )
            .join(User, User.id == KnowledgeBase.owner_id)
            .outerjoin(
                Document,
                (Document.knowledge_base_id == KnowledgeBase.id) & Document.deleted_at.is_(None),
            )
            .where(role.is_not(None))
            .group_by(KnowledgeBase.id)
            .order_by(role, KnowledgeBase.created_at, KnowledgeBase.id)
        )
        if kb_id is not None:
            query = query.where(KnowledgeBase.id == kb_id)
        return [dict(row) for row in self.db.execute(query).mappings()]

    def role(self, kb_id, user_id):
        return role_for(self.db, kb_id, user_id)

    def library_named(self, owner_id, name):
        return self.db.scalar(
            select(KnowledgeBase.id).where(
                KnowledgeBase.owner_id == owner_id, KnowledgeBase.name == name
            )
        )

    def update_knowledge_base(self, kb_id, changes):
        self.db.execute(update(KnowledgeBase).where(KnowledgeBase.id == kb_id).values(**changes))
