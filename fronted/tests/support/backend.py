import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

import chromadb
import uvicorn
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend"))

from app.agent import graph as agent_graph
from app.config import Settings
from app.infrastructure.db.migrate import upgrade
from app.main import create_app
from app.runtime import Runtime


class Embeddings:
    def dense(self, texts):
        return [[1.0, 0.0] for _ in texts]

    def close(self):
        pass


class ScriptedModel(BaseChatModel):
    @property
    def _llm_type(self):
        return "isolated-browser-fixture"

    def bind_tools(self, tools, **options):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if isinstance(messages[-1], ToolMessage):
            message = AIMessage(content="根据原文，知微引用支持原文核验 [1]。")
        else:
            message = AIMessage(content="", tool_calls=[{
                "name": "read_file", "args": {"query": "知微"}, "id": "test-read",
            }])
        return ChatResult(generations=[ChatGeneration(message=message)])


def main():
    agent_graph.get_model = ScriptedModel
    with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        settings = Settings(_env_file=None, data_dir=Path(temp),
                            cors_origins=["http://localhost:19301"])
        runtime = Runtime(settings, client=chromadb.EphemeralClient(), embeddings=Embeddings())
        upgrade(runtime.engine)
        runtime.identity.create_user("owner", "fixture-owner-password")
        runtime.identity.create_user("viewer", "fixture-viewer-password")
        runtime.identity.create_user("manager", "fixture-manager-password", system_role="admin")
        stop = Event()

        def worker():
            with runtime.worker_lock():
                while not stop.is_set():
                    if not runtime.processing.process_next():
                        stop.wait(0.1)

        thread = Thread(target=worker, daemon=True)
        thread.start()
        try:
            uvicorn.run(create_app(settings, runtime), host="127.0.0.1", port=19302)
        finally:
            stop.set()
            thread.join()


if __name__ == "__main__":
    main()
