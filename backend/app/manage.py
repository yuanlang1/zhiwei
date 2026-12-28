import argparse
from getpass import getpass
from uuid import UUID

from sqlalchemy import inspect, select

from app.application.identity import IdentityService
from app.config import get_settings
from app.error_codes import ServiceError
from app.infrastructure.db.identity_repository import IdentityRepository
from app.infrastructure.db.migrate import upgrade
from app.infrastructure.db.models import Document, KnowledgeBase, User
from app.infrastructure.db.repositories import RepositoryStore
from app.infrastructure.db.session import SessionFactory, database_engine
from app.runtime import Runtime


def import_legacy(engine, username: str) -> int:
    if not inspect(engine).has_table("legacy_documents"):
        return 0
    factory = SessionFactory(engine)
    with factory.begin() as db:
        owner = db.scalar(select(User).where(User.username == username))
        if owner is None:
            raise ValueError("请先创建旧文件的归属账号。")
        kb = db.scalar(
            select(KnowledgeBase)
            .where(
                KnowledgeBase.owner_id == owner.id,
                KnowledgeBase.deleted_at.is_(None),
                KnowledgeBase.visibility == "private",
                KnowledgeBase.name == "我的知识库",
            )
        )
        if kb is None:
            raise ValueError("归属账号没有私密的默认知识库。")
        rows = (
            db.connection()
            .exec_driver_sql(
                "SELECT id,filename,stored_name,content_hash,size_bytes,file_type,uploaded_at "
                "FROM legacy_documents ORDER BY uploaded_at,id"
            )
            .mappings()
        )
        count = 0
        for row in rows:
            if db.get(Document, row["id"]) is None:
                duplicate = db.scalar(
                    select(Document.id).where(
                        Document.knowledge_base_id == kb.id,
                        Document.content_hash == row["content_hash"],
                        Document.deleted_at.is_(None),
                    )
                )
                if duplicate is None:
                    db.add(Document(**row, knowledge_base_id=kb.id, uploaded_by=owner.id))
                    count += 1
        return count


def main():
    parser = argparse.ArgumentParser()
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("migrate")
    subcommands.add_parser("create-admin").add_argument("username")
    subcommands.add_parser("create-user").add_argument("username")
    subcommands.add_parser("import-legacy").add_argument("username")
    subcommands.add_parser("rebuild-index").add_argument("--knowledge-base-id", type=UUID, required=True)
    args = parser.parse_args()
    if args.command == "rebuild-index":
        runtime = Runtime(get_settings())
        try:
            upgrade(runtime.engine)
            count = runtime.processing.rebuild_index(str(args.knowledge_base_id))
            print(f"索引重建完成，已切换 {count} 个片段。")
        except ServiceError as exc:
            parser.exit(status=1, message=f"{exc.message}\n")
        finally:
            runtime.close()
        return
    engine = database_engine(get_settings().data_dir / "metadata.sqlite3")
    try:
        upgrade(engine)
        if args.command in ("create-user", "create-admin"):
            password = getpass("密码：")
            if password != getpass("确认密码："):
                parser.error("两次密码不一致。")
            store = RepositoryStore(SessionFactory(engine), IdentityRepository)
            role = "admin" if args.command == "create-admin" else "user"
            try:
                kb_id = IdentityService(store).create_user(
                    args.username, password, system_role=role
                )
            except ServiceError as exc:
                parser.error(exc.message)
            print("管理员创建成功。" if role == "admin" else kb_id)
        if args.command == "import-legacy":
            print(f"导入 {import_legacy(engine, args.username)} 份旧文件，状态为待处理。")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
