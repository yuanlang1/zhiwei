"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { BookOpen, FileText, Plus, Send } from "lucide-react";
import { MarkdownText } from "@/components/thread/markdown-text";
import { FileManager } from "@/components/documents/file-manager";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  api,
  json,
  streamAnswer,
  type ChatMessage,
  type Citation,
  type Conversation,
  type ConversationPage,
  type KnowledgeBase,
} from "@/lib/knowledge-api";

export function Thread({
  knowledgeBase,
  conversationId,
  setConversation,
}: {
  knowledgeBase: KnowledgeBase;
  conversationId: string | null;
  setConversation: (id: string | null) => void;
}) {
  const [loadedId, setLoadedId] = useState<string | null>(null);
  const loadingThread = conversationId !== null && conversationId !== loadedId;
  const [history, setHistory] = useState<ConversationPage>({
    items: [],
    next_offset: null,
  });
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const [files, setFiles] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [citations, setCitations] = useState<Citation[]>([]);
  const [selectedSource, setSource] = useState<Citation | null>(null);
  const controller = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const root = `/api/knowledge-bases/${knowledgeBase.id}/conversations`;
  const busy = Boolean(pending);

  const loadHistory = useCallback(
    async (offset = 0) => {
      const page = await api<ConversationPage>(`${root}?offset=${offset}`);
      setHistory((previous) => ({
        ...page,
        items: offset ? [...previous.items, ...page.items] : page.items,
      }));
    },
    [root],
  );

  useEffect(() => {
    void loadHistory().catch((error) => setError(error.message));
    return () => controller.current?.abort();
  }, [loadHistory]);

  useEffect(() => {
    if (!conversationId || !loadingThread) return;
    const request = new AbortController();
    void api<ChatMessage[]>(
      `/api/conversations/${conversationId}/messages?kb_id=${knowledgeBase.id}`,
      {
        signal: request.signal,
      },
    )
      .then((items) => {
        setMessages(items);
        setLoadedId(conversationId);
      })
      .catch((error) => {
        if (!request.signal.aborted) setError(error.message);
      });
    return () => request.abort();
  }, [conversationId, knowledgeBase.id, loadingThread]);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages, pending]);

  async function send(question: string, requestId = crypto.randomUUID()) {
    if (!question || busy || loadingThread) return;
    const request = new AbortController();
    controller.current = request;
    setPending(question);
    setInput("");
    setError("");
    let thread = conversationId;
    try {
      if (!thread) {
        const conversation = await api<Conversation>(root, {
          ...json("POST", { title: question.slice(0, 60) }),
          signal: request.signal,
        });
        if (request.signal.aborted) return;
        thread = conversation.id;
        setLoadedId(thread);
        setConversation(thread);
      }
      await streamAnswer(thread, question, requestId, request.signal);
    } catch (error) {
      if (!request.signal.aborted) setError((error as Error).message);
    } finally {
      if (thread) {
        await api<ChatMessage[]>(`/api/conversations/${thread}/messages`)
          .then(setMessages)
          .catch((error) => {
            if (!request.signal.aborted) setError(error.message);
          });
        void loadHistory().catch((error) => setError(error.message));
      }
      setPending("");
      controller.current = null;
    }
  }

  function choose(id: string | null) {
    if (id && id === loadedId) {
      setHistoryOpen(false);
      return;
    }
    setLoadedId(null);
    setMessages([]);
    setError("");
    setInput("");
    setHistoryOpen(false);
    setConversation(id);
  }

  async function openSources(messageId: string, number?: number) {
    try {
      const items = await api<Citation[]>(
        `/api/messages/${messageId}/citations`,
      );
      setCitations(items);
      setSource(
        items.find((item) => item.number === number) ?? items[0] ?? null,
      );
    } catch (error) {
      setError((error as Error).message);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void send(input.trim());
  }

  const historyList = (
    <div className="flex flex-col gap-2 px-3">
      {history.items.map((item) => (
        <Button
          key={item.id}
          variant={conversationId === item.id ? "secondary" : "ghost"}
          className="justify-start"
          disabled={busy}
          onClick={() => choose(item.id)}
        >
          <span className="truncate">{item.title}</span>
        </Button>
      ))}
      {history.next_offset !== null && (
        <Button
          variant="ghost"
          onClick={() =>
            void loadHistory(history.next_offset!).catch((error) =>
              setError(error.message),
            )
          }
        >
          加载更多
        </Button>
      )}
    </div>
  );

  return (
    <div className="flex min-h-0 flex-1">
      <FileManager
        knowledgeBase={knowledgeBase}
        open={files}
        onOpenChange={setFiles}
      />
      <aside className="hidden w-64 shrink-0 overflow-y-auto border-r lg:block">
        <div className="flex items-center justify-between p-3">
          <h2 className="font-medium">对话历史</h2>
          <Button
            variant="ghost"
            size="icon"
            aria-label="新建对话"
            disabled={busy}
            onClick={() => choose(null)}
          >
            <Plus />
          </Button>
        </div>
        {historyList}
      </aside>
      <Sheet
        open={historyOpen}
        onOpenChange={setHistoryOpen}
      >
        <SheetContent side="left">
          <SheetHeader>
            <SheetTitle>对话历史</SheetTitle>
            <SheetDescription>{knowledgeBase.name}</SheetDescription>
          </SheetHeader>
          {historyList}
        </SheetContent>
      </Sheet>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap justify-between gap-2 border-b px-4 py-2">
          <div className="flex gap-2">
            <Button
              variant="ghost"
              className="lg:hidden"
              onClick={() => setHistoryOpen(true)}
            >
              历史
            </Button>
            <Button
              variant="ghost"
              className="lg:hidden"
              disabled={busy}
              onClick={() => choose(null)}
            >
              新建对话
            </Button>
            {conversationId && !loadingThread && (
              <Button
                variant="ghost"
                asChild
              >
                <a href={`/api/conversations/${conversationId}/export`}>
                  导出 Markdown
                </a>
              </Button>
            )}
          </div>
          <Button
            variant="outline"
            onClick={() => setFiles(true)}
          >
            <FileText />
            知识库文件
          </Button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto flex max-w-3xl flex-col gap-5 px-4 py-6">
            {!messages.length && !pending && (
              <div className="mx-auto py-16 text-center">
                <BookOpen className="mx-auto mb-4 size-8" />
                <h2 className="text-2xl font-semibold break-all">
                  {knowledgeBase.name}
                </h2>
                {knowledgeBase.role === "viewer" && (
                  <p className="mt-2 text-sm break-all text-[#2F6868]">
                    由 {knowledgeBase.owner_name} 共享，对话仅自己可见
                  </p>
                )}
                <p className="text-muted-foreground mt-2 text-sm">
                  语义检索词会发送给阿里云百炼。问答模型会收到当前问题。资料问答还会发送最近最多
                  6 轮已完成问答（合计最多 12,000 字）和最多 5 段原文（每段最多
                  1,000 字）。
                </p>
              </div>
            )}
            {messages.map((message) =>
              message.role === "user" ? (
                <div
                  key={message.id}
                  className="bg-muted self-end rounded-xl px-4 py-3"
                >
                  <p className="whitespace-pre-wrap">{message.content}</p>
                  {message.status === "failed" && message.client_request_id && (
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={busy}
                      onClick={() =>
                        void send(message.content, message.client_request_id!)
                      }
                    >
                      重试
                    </Button>
                  )}
                </div>
              ) : (
                <article
                  key={message.id}
                  onClick={(event) => {
                    const href = (event.target as Element)
                      .closest("a")
                      ?.getAttribute("href");
                    if (href?.startsWith("#citation-")) {
                      event.preventDefault();
                      void openSources(message.id, Number(href.slice(10)));
                    }
                  }}
                >
                  <MarkdownText>
                    {message.content.replace(
                      /\[(\d+)\]/g,
                      "[$1](#citation-$1)",
                    )}
                  </MarkdownText>
                  {/\[\d+\]/.test(message.content) && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => void openSources(message.id)}
                    >
                      查看引用
                    </Button>
                  )}
                </article>
              ),
            )}
            {pending && (
              <p className="bg-muted self-end rounded-xl px-4 py-3">
                {pending}
              </p>
            )}
            {pending && <div aria-live="polite">正在检索并生成回答…</div>}
            <div ref={end} />
          </div>
        </div>
        <form
          onSubmit={submit}
          className="mx-auto flex w-full max-w-3xl items-end gap-2 px-4 py-3"
        >
          <div className="min-w-0 flex-1">
            {error && (
              <p
                role="alert"
                className="mb-2 text-sm text-red-700"
              >
                {error}
              </p>
            )}
            <Textarea
              value={input}
              maxLength={2000}
              aria-label="输入问题"
              placeholder="向当前知识库提问"
              disabled={loadingThread}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (
                  event.key === "Enter" &&
                  !event.shiftKey &&
                  !event.nativeEvent.isComposing
                ) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
            />
          </div>
          {busy ? (
            <Button
              type="button"
              onClick={() => controller.current?.abort()}
            >
              停止
            </Button>
          ) : (
            <Button
              type="submit"
              disabled={loadingThread || !input.trim()}
            >
              <Send />
              发送
            </Button>
          )}
        </form>
      </div>
      <Sheet
        open={Boolean(selectedSource)}
        onOpenChange={(open) => {
          if (!open) setSource(null);
        }}
      >
        <SheetContent className="w-full overflow-y-auto p-5 sm:max-w-md">
          <SheetHeader className="p-0">
            <SheetTitle>引用原文</SheetTitle>
            <SheetDescription>{selectedSource?.file_name}</SheetDescription>
          </SheetHeader>
          {selectedSource && (
            <>
              <p className="text-muted-foreground text-sm">
                {selectedSource.locator.page
                  ? `第 ${selectedSource.locator.page} 页`
                  : `片段 ${selectedSource.locator.ordinal}`}
              </p>
              <blockquote className="bg-muted rounded border-l-4 px-4 py-3 whitespace-pre-wrap">
                {selectedSource.excerpt}
              </blockquote>
              {selectedSource.source_url ? (
                <a
                  className="underline"
                  href={selectedSource.source_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  打开原文
                </a>
              ) : (
                <p
                  role="status"
                  className="text-sm"
                >
                  来源已不可用，以上是历史引用摘录。
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                {citations.map((item) => (
                  <Button
                    key={item.id}
                    variant={
                      item.id === selectedSource.id ? "secondary" : "outline"
                    }
                    onClick={() => setSource(item)}
                  >
                    {item.number}
                  </Button>
                ))}
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}
