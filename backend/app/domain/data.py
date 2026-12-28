from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4


def new_id() -> str:
    return str(uuid4())


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class TextChunk:
    id: str
    document_id: str
    ordinal: int
    content: str
    content_hash: str
    locator: dict
