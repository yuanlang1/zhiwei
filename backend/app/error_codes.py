from enum import IntEnum

RETRYABLE_HTTP_STATUSES = frozenset((429, 500, 503, 507))


class Code(IntEnum):
    SUCCESS = 0
    INVALID_ARGUMENT = 40001
    BATCH_LIMIT_EXCEEDED = 40002
    UNSUPPORTED_FILE_TYPE = 40003
    EMPTY_FILE = 40004
    FILE_TOO_LARGE = 40005
    DOCUMENT_PARSE_FAILED = 40006
    DOCUMENT_HAS_NO_TEXT = 40007
    UNAUTHENTICATED = 40101
    FORBIDDEN = 40301
    DOCUMENT_NOT_FOUND = 40401
    NOT_FOUND = 40402
    DOCUMENT_BUSY = 40903
    CONFLICT = 40904
    KNOWLEDGE_BASE_NOT_READY = 42201
    RATE_LIMITED = 42901
    STORAGE_ERROR = 50001
    INTERNAL_ERROR = 50002
    VECTOR_SERVICE_UNAVAILABLE = 50301
    EMBEDDING_UNAVAILABLE = 50302
    LLM_UNAVAILABLE = 50304


class ServiceError(Exception):
    def __init__(self, code: Code, message: str, *, status: int = 400, other: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.other = other


class StorageFailure(Exception):
    pass
