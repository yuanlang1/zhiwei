export type Visibility = "private" | "public";
export type Account = {
  id: string;
  username: string;
  system_role: "user" | "admin";
  must_change_password: boolean;
  knowledge_bases: KnowledgeBase[];
};
export type KnowledgeBase = {
  id: string;
  name: string;
  owner_name: string;
  visibility: Visibility;
  moderation_status: "active" | "suspended";
  suspended_reason: string | null;
  role: "owner" | "viewer";
  document_count: number;
  ready_count: number;
};
export type Conversation = {
  id: string;
  knowledge_base_id: string;
  title: string;
};
export type ConversationPage = {
  items: Conversation[];
  next_offset: number | null;
};
export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: "running" | "failed" | "completed";
  client_request_id?: string | null;
};
export type Citation = {
  id: string;
  number: number;
  file_name: string;
  locator: { page: number | null; ordinal: number };
  excerpt: string;
  source_url: string | null;
};
export type Answer = {
  user_message_id: string;
  answer_message_id: string;
  answer: string;
  citations: Citation[];
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export function json(method: string, data: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, cache: "no-store" });
  const body = await response.json();
  if (!response.ok || !body.success)
    throw new ApiError(response.status, body.message || "请求失败。");
  return body.data as T;
}

export async function streamAnswer(
  conversationId: string,
  question: string,
  requestId: string,
  signal: AbortSignal,
): Promise<Answer> {
  const response = await fetch(
    `/api/conversations/${conversationId}/messages/stream`,
    {
      ...json("POST", { question, client_request_id: requestId }),
      signal,
    },
  );
  if (!response.ok) {
    const body = await response.json();
    throw new ApiError(response.status, body.message || "问答请求失败。");
  }
  const reader = response
    .body!.pipeThrough(new TextDecoderStream())
    .getReader();
  let buffer = "";
  try {
    while (true) {
      const result = await reader.read();
      if (result.done) break;
      buffer += result.value;
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const [event, data] = buffer.slice(0, boundary).split("\n");
        buffer = buffer.slice(boundary + 2);
        if (event === "event: answer") return JSON.parse(data.slice(6));
        if (event === "event: error")
          throw new Error(JSON.parse(data.slice(6)).message);
        boundary = buffer.indexOf("\n\n");
      }
    }
  } finally {
    await reader.cancel();
  }
  throw new Error("回答连接已断开，请重试。");
}
