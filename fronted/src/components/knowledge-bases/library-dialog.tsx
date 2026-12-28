"use client";

import { FormEvent, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Globe2, LockKeyhole, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  api,
  json,
  type KnowledgeBase,
  type Visibility,
} from "@/lib/knowledge-api";

export function LibraryDialog({
  library,
  onClose,
  onSaved,
}: {
  library: KnowledgeBase | null;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const [name, setName] = useState(library?.name ?? "");
  const [visibility, setVisibility] = useState<Visibility>(
    library?.visibility ?? "private",
  );
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const changedName = name.trim() !== library?.name;
  const changedVisibility = visibility !== library?.visibility;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const root = "/api/knowledge-bases";
      if (!library) {
        await api(root, json("POST", { name: name.trim(), visibility }));
      } else if (deleting) {
        await api(`${root}/${library.id}`, { method: "DELETE" });
      } else {
        await api(
          `${root}/${library.id}`,
          json("PATCH", {
            ...(changedName && { name: name.trim() }),
            ...(changedVisibility && { visibility }),
          }),
        );
      }
      await onSaved();
    } catch (error) {
      setError((error as Error).message);
      setBusy(false);
    }
  }

  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open && !busy) onClose();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/35" />
        <Dialog.Content className="fixed top-1/2 left-1/2 z-50 max-h-[90dvh] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
          <Dialog.Title className="text-xl font-semibold">
            {deleting ? "删除知识库" : library ? "知识库设置" : "新建知识库"}
          </Dialog.Title>
          <Dialog.Close asChild>
            <Button
              className="absolute top-4 right-4"
              variant="ghost"
              size="icon"
              aria-label="关闭"
              disabled={busy}
            >
              <X />
            </Button>
          </Dialog.Close>
          <Dialog.Description className="mt-2 text-sm leading-6 break-all text-neutral-600">
            {deleting
              ? `确认删除「${library?.name}」？原文件和索引将被清理，所有人都将无法访问此库及相关会话。此操作无法撤销。`
              : "每个知识库单独检索资料。对话历史仅本人可见。"}
          </Dialog.Description>
          <form
            onSubmit={submit}
            className="mt-5 space-y-5"
          >
            {!deleting && (
              <>
                <label className="block text-sm font-medium">
                  知识库名称
                  <Input
                    className="mt-2 font-normal"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="例如，论文知识库"
                    maxLength={100}
                    required
                    disabled={busy}
                  />
                </label>
                <fieldset
                  className="space-y-2"
                  disabled={busy}
                >
                  <legend className="mb-2 text-sm font-medium">访问权限</legend>
                  {(["private", "public"] as const).map((value) => (
                    <label
                      key={value}
                      className="flex cursor-pointer items-start gap-3 rounded-lg border p-3 text-sm has-checked:border-[#2F6868] has-checked:bg-[#f0f7f4]"
                    >
                      <input
                        type="radio"
                        name="visibility"
                        className="mt-1 accent-[#2F6868]"
                        disabled={
                          value === "public" &&
                          library?.moderation_status === "suspended"
                        }
                        value={value}
                        checked={visibility === value}
                        onChange={() => setVisibility(value)}
                      />
                      <span>
                        <span className="flex items-center gap-1.5 font-medium">
                          {value === "private" ? (
                            <>
                              <LockKeyhole className="size-4" />
                              私密
                            </>
                          ) : (
                            <>
                              <Globe2 className="size-4" />
                              公开
                            </>
                          )}
                        </span>
                        <span className="mt-1 block text-xs leading-5 text-neutral-600">
                          {value === "private"
                            ? "仅自己可以访问。"
                            : "所有登录用户都能提问、查看和下载原文件。"}
                        </span>
                      </span>
                    </label>
                  ))}
                  {library?.moderation_status === "suspended" && (
                    <p className="text-sm break-all text-amber-800">
                      管理员已下架此库，暂时无法公开。原因是
                      {library.suspended_reason}
                    </p>
                  )}
                  {changedVisibility &&
                    (visibility === "public" || library) && (
                      <p className="text-xs leading-5 text-amber-800">
                        {visibility === "public"
                          ? "公开范围包括以后上传的文件。已下载的文件无法收回。"
                          : "保存后，其他用户将无法继续访问此库及相关会话。"}
                      </p>
                    )}
                </fieldset>
              </>
            )}
            {error && (
              <p
                role="alert"
                className="text-sm text-red-700"
              >
                {error}
              </p>
            )}
            <div className="flex flex-wrap items-center justify-end gap-2">
              {library && !deleting && (
                <Button
                  type="button"
                  variant="ghost"
                  className="mr-auto px-1 text-red-700 hover:bg-red-50 hover:text-red-800"
                  disabled={busy}
                  onClick={() => {
                    setDeleting(true);
                    setError("");
                  }}
                >
                  <Trash2 />
                  删除
                </Button>
              )}
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={onClose}
              >
                取消
              </Button>
              <Button
                type="submit"
                variant={deleting ? "destructive" : "brand"}
                disabled={
                  busy ||
                  (!deleting &&
                    (!name.trim() || (!changedName && !changedVisibility)))
                }
              >
                {busy
                  ? "处理中…"
                  : deleting
                    ? "确认删除"
                    : library
                      ? "保存"
                      : "创建知识库"}
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
