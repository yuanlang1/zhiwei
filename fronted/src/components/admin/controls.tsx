"use client";

import { useEffect, useState, type ReactNode } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Search, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { adminApi, states } from "@/lib/admin-api";

export function Badge({ value }: { value: string }) {
  const tone = ["disabled", "suspended", "failed", "interrupted"].includes(
    value,
  )
    ? "bg-red-50 text-red-800"
    : ["active", "public", "completed", "ready", "success"].includes(value)
      ? "bg-emerald-50 text-emerald-800"
      : "bg-neutral-100 text-neutral-700";
  return (
    <span className={`inline-flex rounded-md px-2 py-1 text-xs ${tone}`}>
      {states[value] ?? value}
    </span>
  );
}

type ListProps<T> = {
  path: string;
  placeholder: string;
  filters?: Record<string, string[]>;
  columns: string[];
  render: (item: T) => ReactNode;
  extra?: ReactNode;
  version?: number;
};

export function AdminTable<T extends { id: string }>({
  path,
  placeholder,
  filters = {},
  columns,
  render,
  extra,
  version,
}: ListProps<T>) {
  const [query, setQuery] = useState<Record<string, string>>({});
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<{ items: T[]; total: number }>();
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const limit = 10;
  const url =
    path +
    "?" +
    new URLSearchParams({
      ...query,
      limit: String(limit),
      offset: String(offset),
    });
  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setError("");
      setResult(undefined);
      void adminApi<{ items: T[]; total: number }>(url, {
        signal: controller.signal,
      })
        .then((data) => {
          if (!data.items.length && offset > 0) setOffset(0);
          else setResult(data);
        })
        .catch((err) => {
          if (!controller.signal.aborted) setError(err.message);
        });
    }, 150);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [url, version, refresh, offset]);
  function filter(key: string, value: string) {
    const next = { ...query };
    if (value) next[key] = value;
    else delete next[key];
    setOffset(0);
    setQuery(next);
  }
  return (
    <div className="panel overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 p-5">
        <div className="relative w-full max-w-xs">
          <Search className="absolute top-2.5 left-3 size-4 text-neutral-500" />
          <Input
            className="pl-9"
            type="search"
            maxLength={100}
            aria-label={placeholder}
            placeholder={placeholder}
            value={query.q ?? ""}
            onChange={(e) => filter("q", e.target.value)}
          />
        </div>
        {Object.entries(filters).map(([key, [label, ...values]]) => (
          <select
            key={key}
            aria-label={label}
            value={query[key] ?? ""}
            onChange={(e) => filter(key, e.target.value)}
          >
            <option value="">{label}</option>
            {values.map((value) => (
              <option
                key={value}
                value={value}
              >
                {states[value]}
              </option>
            ))}
          </select>
        ))}
        <Button
          size="icon"
          variant="outline"
          aria-label="刷新"
          onClick={() => setRefresh((v) => v + 1)}
        >
          <RefreshCw />
        </Button>
        {extra && <div className="ml-auto">{extra}</div>}
      </div>
      <div className="overflow-x-auto">
        <table>
          <thead>
            <tr>
              {columns.map((label) => (
                <th key={label}>{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {result?.items.map((item) => (
              <tr key={item.id}>{render(item)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      {error ? (
        <p
          role="alert"
          className="p-6 text-red-700"
        >
          {error}
        </p>
      ) : (
        !result?.items.length && (
          <p className="py-16 text-center text-sm text-neutral-500">
            {result ? "暂无匹配记录" : "正在读取…"}
          </p>
        )
      )}
      <footer className="flex items-center justify-between gap-3 p-4 text-sm text-neutral-600">
        <span>{result ? `共 ${result.total} 条` : ""}</span>
        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            size="sm"
            disabled={!offset}
            onClick={() => setOffset(offset - limit)}
          >
            上一页
          </Button>
          {offset / limit + 1}
          <Button
            variant="outline"
            size="sm"
            disabled={!result || result.total <= offset + limit}
            onClick={() => setOffset(offset + limit)}
          >
            下一页
          </Button>
        </div>
      </footer>
    </div>
  );
}

export type Action = {
  title: string;
  description: string;
  details?: ReactNode;
  field?: "username" | "reason";
  danger?: boolean;
  run?: (value: string) => Promise<{ temporary_password?: string } | null>;
};

export function ActionDialog({
  action,
  close,
  onSuccess,
}: {
  action: Action;
  close: () => void;
  onSuccess: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [password, setPassword] = useState("");
  const [value, setValue] = useState("");
  const canSubmit = action.run && !password;
  return (
    <Dialog.Root
      open
      onOpenChange={(show) => {
        if (!show && !busy && !password) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/35" />
        <Dialog.Content className="fixed top-1/2 left-1/2 z-50 max-h-[90dvh] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 space-y-4 overflow-y-auto rounded-xl bg-white p-6 shadow-xl">
          <Dialog.Title className="text-xl font-semibold">
            {password ? "临时密码" : action.title}
          </Dialog.Title>
          <Dialog.Description className="text-sm leading-6 break-all text-neutral-600">
            {password
              ? "仅本次显示，请通过安全渠道交给本人。首次登录后必须设置新密码。"
              : action.description}
          </Dialog.Description>
          {password && (
            <code className="block rounded-lg bg-neutral-100 p-4 text-center text-base select-all">
              {password}
            </code>
          )}
          {action.details}
          <form
            className="space-y-4"
            onSubmit={async (e) => {
              e.preventDefault();
              if (!action.run || busy || password) return;
              setBusy(true);
              try {
                const data = await action.run(value.trim());
                onSuccess();
                if (data?.temporary_password)
                  setPassword(data.temporary_password);
                else close();
              } catch (err) {
                setError((err as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            {action.field && !password && (
              <label className="block text-sm font-medium">
                {action.field === "reason" ? "下架原因" : "用户名"}
                <Input
                  className="mt-2"
                  required
                  disabled={busy}
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                  maxLength={action.field === "reason" ? 300 : 64}
                />
              </label>
            )}
            {error && (
              <p
                className="text-sm text-red-700"
                role="alert"
              >
                {error}
              </p>
            )}
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={close}
              >
                {password ? "已保存密码" : canSubmit ? "取消" : "关闭"}
              </Button>
              {canSubmit && (
                <Button
                  variant={action.danger ? "destructive" : "brand"}
                  disabled={busy || Boolean(action.field && !value.trim())}
                >
                  {busy ? "正在处理…" : "确认" + action.title}
                </Button>
              )}
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
