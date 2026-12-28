from pydantic import BaseModel


class ConversationResp(BaseModel):
    id: str
    knowledge_base_id: str
    title: str
    created_at: str
    updated_at: str


class ConversationPageResp(BaseModel):
    items: list[ConversationResp]
    next_offset: int | None


class MessageResp(BaseModel):
    id: str
    role: str
    content: str
    status: str
    created_at: str
    client_request_id: str | None


class CitationResp(BaseModel):
    id: str
    number: int
    file_name: str
    locator: dict
    excerpt: str
    source_url: str | None
    source_status: str


class AnswerResp(BaseModel):
    user_message_id: str
    answer_message_id: str
    answer: str
    citations: list[CitationResp]
    source_status: str
    created_at: str
