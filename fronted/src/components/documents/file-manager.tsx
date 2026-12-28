"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { api, json, type KnowledgeBase } from "@/lib/knowledge-api";

type DocumentItem = {
  id: string;
  file_name: string;
  file_type: string;
  status: "pending" | "processing" | "ready" | "failed" | "deleted";
  reprocessing: boolean;
  uploaded_at: string;
  vector_count: number;
  last_error: string | null;
  download_url: string;
};

type UploadResult = {
  accepted: { file_name: string; existing_document_id: string | null }[];
  rejected: { file_name: string; message: string }[];
};

type DeleteResult = { document_id: string; outcome: string; message: string };

const labels = {
  pending: "待处理",
  processing: "处理中",
  ready: "可问答",
  failed: "处理失败",
  deleted: "删除失败",
};

const formatDate = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  dateStyle: "short",
  timeStyle: "short",
});

export function FileManager({
  knowledgeBase,
  open,
  onOpenChange,
}: {
  knowledgeBase: KnowledgeBase;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const path = `/api/knowledge-bases/${knowledgeBase.id}/documents`;
  const [items, setItems] = useState<DocumentItem[]>([]);
  const [checked, setChecked] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const owner = knowledgeBase.role === "owner";
  const active = items.some(
    (item) => item.status === "processing" || item.reprocessing,
  );
  const pending = items.some(
    (item) => item.status === "pending" || item.status === "failed",
  );
  const deletable = items
    .filter((item) => item.status !== "processing" && !item.reprocessing)
    .map((item) => item.id);

  const refresh = useCallback(async () => {
    try {
      setItems(await api<DocumentItem[]>(path));
    } catch (error) {
      setItems([]);
      setError((error as Error).message);
    }
  }, [path]);

  useEffect(() => {
    if (open) void refresh();
  }, [open, refresh]);

  useEffect(() => {
    if (active) {
      const timer = setInterval(refresh, 1500);
      return () => clearInterval(timer);
    }
  }, [active, refresh]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      await refresh();
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function upload(files: FileList | null) {
    if (!files?.length) return;
    if (files.length > 20) {
      setError("每批最多上传 20 个文件。");
      return;
    }
    const data = new FormData();
    for (const file of files) data.append("files", file);
    void run(async () => {
      const result = await api<UploadResult>(path, {
        method: "POST",
        body: data,
      });
      const duplicates = result.accepted.filter(
        (item) => item.existing_document_id,
      ).length;
      setNotice(
        [
          `新增 ${result.accepted.length - duplicates} 个，重复 ${duplicates} 个，失败 ${result.rejected.length} 个。`,
          ...result.rejected.map(
            (item) => `${item.file_name}：${item.message}`,
          ),
        ].join("\n"),
      );
    });
  }

  function process(id?: string, reprocess = false) {
    void run(async () => {
      await api(
        id ? `/api/documents/${id}/process` : `${path}/index`,
        reprocess ? json("POST", { reprocess: true }) : { method: "POST" },
      );
      setNotice("已提交处理。");
    });
  }

  function remove(ids: string[]) {
    if (!window.confirm(`删除这 ${ids.length} 个文件？`)) return;
    void run(async () => {
      const results = await api<DeleteResult[]>(
        `${path}/batch-delete`,
        json("POST", { document_ids: ids }),
      );
      setChecked((previous) =>
        previous.filter((id) =>
          results.some(
            (result) =>
              result.document_id === id && result.outcome === "failed",
          ),
        ),
      );
      const removed = results.filter(
        (result) => result.outcome === "deleted",
      ).length;
      setNotice(
        [
          `已删除 ${removed} 个文件。`,
          ...results.filter((item) => item.message).map((item) => item.message),
        ].join("\n"),
      );
    });
  }

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
    >
      <SheetContent className="w-full gap-0 sm:max-w-[880px]">
        <SheetHeader className="border-b px-6 py-5">
          <SheetTitle>知识库文件</SheetTitle>
          <SheetDescription>
            <span className="break-all">{knowledgeBase.name}</span>
            {owner ? (
              <>
                {" · TXT、Markdown、PDF · 每批 20 个，单文件 50 MiB"}
                <span className="mt-1 block">
                  处理时会将提取的文字片段发送给阿里云百炼生成向量。
                </span>
                {knowledgeBase.visibility === "public" && (
                  <strong className="mt-1 block text-amber-800">
                    此库已公开，所有登录用户都能查看和下载新上传的文件。
                  </strong>
                )}
              </>
            ) : (
              <span className="mt-1 block break-all">
                由 {knowledgeBase.owner_name} 共享，可查看原文和提问。
              </span>
            )}
          </SheetDescription>
        </SheetHeader>
        <div className="space-y-4 overflow-y-auto p-5">
          <div className="flex flex-wrap gap-2">
            {owner && (
              <Button
                disabled={busy}
                onClick={() => input.current?.click()}
              >
                上传文件
              </Button>
            )}
            {owner && (
              <Button
                variant="outline"
                disabled={busy || !pending}
                onClick={() => process()}
              >
                全部处理
              </Button>
            )}
            {owner && (
              <Button
                variant="outline"
                disabled={busy || !checked.length}
                onClick={() =>
                  remove(checked.filter((id) => deletable.includes(id)))
                }
              >
                删除所选
              </Button>
            )}
            <Button
              variant="outline"
              onClick={() => {
                setError("");
                void refresh();
              }}
            >
              刷新
            </Button>
          </div>
          {owner && (
            <div
              className="text-muted-foreground rounded border border-dashed px-4 py-5 text-center text-sm"
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => {
                event.preventDefault();
                if (!busy) upload(event.dataTransfer.files);
              }}
            >
              拖入文件，或点击上传文件
              <input
                ref={input}
                type="file"
                multiple
                className="sr-only"
                aria-label="上传知识库文件"
                accept=".txt,.md,.markdown,.pdf"
                onChange={(event) => {
                  upload(event.target.files);
                  event.target.value = "";
                }}
              />
            </div>
          )}
          {error && (
            <p
              role="alert"
              className="text-sm text-red-700"
            >
              {error}
            </p>
          )}
          {notice && (
            <p
              role="status"
              className="text-sm whitespace-pre-line"
            >
              {notice}
            </p>
          )}
          {items.length ? (
            <div className="overflow-x-auto rounded border">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="bg-muted/40 border-b">
                    {owner && (
                      <th className="p-3">
                        <input
                          type="checkbox"
                          aria-label="选择全部可删除文件"
                          checked={
                            deletable.length > 0 &&
                            deletable.every((id) => checked.includes(id))
                          }
                          onChange={(event) =>
                            setChecked(event.target.checked ? deletable : [])
                          }
                        />
                      </th>
                    )}
                    <th className="p-3">文件</th>
                    <th className="p-3">状态</th>
                    <th className="p-3">上传时间</th>
                    {owner && <th className="p-3">操作</th>}
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr
                      key={item.id}
                      className="border-b last:border-0"
                    >
                      {owner && (
                        <td className="p-3">
                          <input
                            type="checkbox"
                            aria-label={`选择 ${item.file_name}`}
                            disabled={item.status === "processing"}
                            checked={checked.includes(item.id)}
                            onChange={(event) =>
                              setChecked(
                                event.target.checked
                                  ? [...checked, item.id]
                                  : checked.filter((id) => id !== item.id),
                              )
                            }
                          />
                        </td>
                      )}
                      <td className="p-3 break-all">
                        {item.status === "deleted" ? (
                          item.file_name
                        ) : (
                          <a
                            href={item.download_url}
                            target="_blank"
                            rel="noreferrer"
                            className="underline"
                          >
                            {item.file_name}
                          </a>
                        )}
                        {item.last_error && (
                          <p className="mt-1 text-xs text-red-700">
                            {item.last_error}
                          </p>
                        )}
                      </td>
                      <td className="p-3 whitespace-nowrap">
                        {item.reprocessing
                          ? "可问答（重新处理中）"
                          : labels[item.status]}
                        <div className="text-muted-foreground text-xs">
                          {item.vector_count} 个片段
                        </div>
                      </td>
                      <td className="p-3 whitespace-nowrap">
                        {formatDate.format(new Date(item.uploaded_at))}
                      </td>
                      {owner && (
                        <td className="p-3 whitespace-nowrap">
                          {(item.status === "pending" ||
                            (item.status === "ready" &&
                              item.file_type === "pdf")) && (
                            <div>
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={busy || item.reprocessing}
                                onClick={() =>
                                  process(item.id, item.status === "ready")
                                }
                              >
                                {item.status === "ready" ? "重新处理" : "处理"}
                              </Button>
                            </div>
                          )}
                          <div>
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={
                                busy ||
                                item.status === "processing" ||
                                item.reprocessing
                              }
                              onClick={() => remove([item.id])}
                            >
                              {item.status === "deleted" ? "重试删除" : "删除"}
                            </Button>
                          </div>
                          {item.status === "failed" && (
                            <div>
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={busy}
                                onClick={() => process(item.id)}
                              >
                                重试
                              </Button>
                            </div>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-muted-foreground text-sm">
              当前知识库没有文件。
            </p>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
