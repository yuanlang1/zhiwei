"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  Ellipsis,
  FolderClosed,
  FolderOpen,
  Globe2,
  LockKeyhole,
  Plus,
  Search,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { KnowledgeBase } from "@/lib/knowledge-api";
import { LibraryDialog } from "./library-dialog";

export function LibraryManager({
  mine,
  shared,
  refresh,
}: {
  mine: KnowledgeBase[];
  shared: KnowledgeBase[];
  refresh: () => Promise<void>;
}) {
  const [showShared, setShowShared] = useState(false);
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<KnowledgeBase | "new" | null>(null);
  const search = query.trim().toLowerCase();
  const items = (showShared ? shared : mine).filter(
    (item) =>
      item.name.toLowerCase().includes(search) ||
      (showShared && item.owner_name.toLowerCase().includes(search)),
  );

  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-[#f7f9f8]">
      <section className="mx-auto max-w-6xl px-5 py-8 sm:px-10 sm:py-12">
        <div className="flex items-center justify-between gap-3">
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            知识库管理
          </h1>
          <Button
            variant="brand"
            onClick={() => setEditing("new")}
          >
            <Plus />
            新建知识库
          </Button>
        </div>
        <div className="mt-7 flex flex-col-reverse justify-between gap-4 border-b border-neutral-200 sm:flex-row sm:gap-6">
          <div
            className="flex gap-6"
            role="group"
            aria-label="知识库分类"
          >
            {["我的知识库", "共享知识库"].map((label, index) => {
              const selected = showShared === (index === 1);
              return (
                <button
                  key={label}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => {
                    setShowShared(index === 1);
                    setQuery("");
                    void refresh();
                  }}
                  className={`-mb-px flex items-center gap-2 border-b-2 pb-3 text-sm transition-colors ${selected ? "border-[#2F6868] font-semibold text-[#235b59]" : "border-transparent text-neutral-600 hover:text-black"}`}
                >
                  {label}
                  <span className="text-xs tabular-nums">
                    {index ? shared.length : mine.length}
                  </span>
                </button>
              );
            })}
          </div>
          <div className="relative sm:mb-3 sm:w-64">
            <Search className="absolute top-2.5 left-3 size-4 text-neutral-500" />
            <Input
              type="search"
              aria-label="搜索知识库"
              className="bg-white pl-9"
              placeholder={showShared ? "搜索知识库或创建者" : "搜索知识库"}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
        </div>
        {items.length ? (
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {items.map((item) => (
              <article
                key={item.id}
                className="relative flex min-w-0 flex-col rounded-xl border border-neutral-200 bg-white shadow-xs transition-colors hover:border-[#8db3ac]"
              >
                {item.role === "owner" && (
                  <Button
                    variant="ghost"
                    size="icon"
                    className="absolute top-5 right-4 z-10 text-neutral-600"
                    aria-label={`管理${item.name}`}
                    title="知识库设置"
                    onClick={() => setEditing(item)}
                  >
                    <Ellipsis className="size-5" />
                  </Button>
                )}
                <Link
                  href={`/?kb=${item.id}`}
                  aria-label={item.name}
                  className="flex flex-1 flex-col rounded-xl p-5 focus-visible:ring-2 focus-visible:ring-[#2F6868]"
                >
                  <div className="flex size-10 items-center justify-center rounded-lg bg-[#e8f3ef] text-[#2F6868]">
                    <FolderClosed className="size-5" />
                  </div>
                  <h2
                    title={item.name}
                    className="mt-4 line-clamp-2 text-lg font-semibold break-all"
                  >
                    {item.name}
                  </h2>
                  <p className="mt-1 mb-6 text-sm text-neutral-600">
                    {item.document_count} 个文档
                    <span className="mx-2 text-neutral-400">·</span>
                    {item.ready_count} 个可问答
                  </p>
                  <div className="mt-auto flex items-center justify-between gap-2 border-t pt-3 text-xs">
                    <span className="flex min-w-0 items-center gap-1.5 text-neutral-600">
                      {item.visibility === "public" ? (
                        <Globe2 className="size-3.5 shrink-0 text-[#2F6868]" />
                      ) : (
                        <LockKeyhole className="size-3.5 shrink-0" />
                      )}
                      <span
                        className="truncate"
                        title={showShared ? item.owner_name : undefined}
                      >
                        {showShared
                          ? `${item.owner_name} 共享`
                          : item.moderation_status === "suspended"
                            ? "已下架 · 私密"
                            : item.visibility === "public"
                              ? "公开"
                              : "私密"}
                      </span>
                    </span>
                    <span className="flex shrink-0 items-center gap-1 font-medium text-[#2F6868]">
                      进入知识库
                      <ArrowUpRight className="size-4" />
                    </span>
                  </div>
                </Link>
              </article>
            ))}
          </div>
        ) : (
          <div
            className="flex flex-col items-center gap-3 py-20 text-center text-sm text-neutral-600"
            role="status"
          >
            <FolderOpen className="size-9 text-[#2F6868]" />
            {search
              ? "没有匹配的知识库，请更换关键词。"
              : showShared
                ? "暂时没有其他用户公开的知识库。"
                : "点击「新建知识库」，按主题整理你的资料。"}
          </div>
        )}
      </section>
      {editing && (
        <LibraryDialog
          library={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            await refresh();
            setShowShared(false);
            setQuery("");
            setEditing(null);
          }}
        />
      )}
    </div>
  );
}
