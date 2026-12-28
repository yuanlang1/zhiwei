"use client";

import Link from "next/link";
import {
  FormEvent,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { parseAsString, useQueryStates } from "nuqs";
import {
  BookOpen,
  Globe2,
  LibraryBig,
  LockKeyhole,
  LogOut,
  MessageSquare,
  ShieldCheck,
} from "lucide-react";
import { Thread } from "@/components/thread";
import { LibraryManager } from "@/components/knowledge-bases/library-manager";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, api, json, type Account } from "@/lib/knowledge-api";

function Workspace({ manage }: { manage: boolean }) {
  const [account, setAccount] = useState<Account | null>();
  const [{ kb, threadId }, setLocation] = useQueryStates({
    kb: parseAsString,
    threadId: parseAsString,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [registering, setRegistering] = useState(false);
  const [registeredUsername, setRegisteredUsername] = useState("");
  const [passwordChanged, setPasswordChanged] = useState(false);
  const authAction = registering ? "注册" : "登录";
  const bases = account?.knowledge_bases ?? [];
  const mine = bases.filter((item) => item.role === "owner");
  const shared = bases.filter((item) => item.role === "viewer");
  const active = kb ? bases.find((item) => item.id === kb) : mine[0];
  const request = useRef<AbortController | null>(null);

  const refresh = useCallback(() => {
    request.current?.abort();
    request.current = new AbortController();
    const { signal } = request.current;
    return api<Account>("/api/users/me", { signal })
      .then((current) => {
        if (signal.aborted) return;
        setAccount(current);
        setError("");
      })
      .catch((error) => {
        if (signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) setAccount(null);
        else {
          setError(error.message);
          setAccount((previous) => previous ?? null);
        }
      });
  }, []);

  useEffect(() => {
    void refresh();
    return () => request.current?.abort();
  }, [refresh]);

  useEffect(() => {
    if (!account?.id) return;
    window.addEventListener("focus", refresh);
    const timer =
      !manage && active?.role === "viewer"
        ? window.setInterval(() => {
            if (!document.hidden) void refresh();
          }, 10000)
        : undefined;
    return () => {
      window.removeEventListener("focus", refresh);
      window.clearInterval(timer);
    };
  }, [account?.id, active?.role, manage, refresh]);

  async function submitCredentials(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    const username = String(form.get("username") ?? "").trim();
    if (!username) {
      setError("请输入用户名。");
      return;
    }
    const credentials = json("POST", {
      username,
      password: form.get("password"),
    });
    setBusy(true);
    try {
      if (registering) {
        await api<null>("/api/auth/register", credentials);
        setRegisteredUsername(username);
        setRegistering(false);
      } else {
        const current = await api<Account>("/api/auth/login", credentials);
        if (
          current.system_role === "admin" &&
          !current.must_change_password &&
          !manage &&
          !kb &&
          !threadId
        ) {
          window.location.assign("/admin");
          return;
        }
        setAccount(current);
        setPasswordChanged(false);
        setRegisteredUsername("");
      }
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    try {
      await api("/api/auth/logout", { method: "POST" });
      request.current?.abort();
      setAccount(null);
      setError("");
      void setLocation({ kb: null, threadId: null });
    } catch (error) {
      setError((error as Error).message);
    }
  }

  if (account === undefined)
    return <main className="p-8">正在检查登录状态…</main>;
  if (account === null)
    return (
      <main className="grid min-h-screen place-items-center px-4">
        <form
          key={authAction}
          className="w-full max-w-sm space-y-4 rounded-xl border p-6 shadow-sm"
          onSubmit={submitCredentials}
        >
          <h1 className="text-2xl font-semibold">{authAction}知微</h1>
          <label className="block space-y-1 text-sm">
            用户名
            <Input
              name="username"
              autoComplete="username"
              defaultValue={registering ? undefined : registeredUsername}
              required
              maxLength={64}
            />
          </label>
          <label className="block space-y-1 text-sm">
            密码
            <Input
              name="password"
              type="password"
              autoComplete={registering ? "new-password" : "current-password"}
              required
              minLength={registering ? 8 : undefined}
              maxLength={128}
            />
          </label>
          {!registering && registeredUsername && !error && (
            <p
              role="status"
              className="text-sm"
            >
              {passwordChanged
                ? "密码已修改，请重新登录。"
                : "注册成功，请登录。"}
            </p>
          )}
          {error && (
            <p
              role="alert"
              className="text-sm text-red-700"
            >
              {error}
            </p>
          )}
          <Button
            type="submit"
            className="w-full"
            disabled={busy}
          >
            {busy ? `${authAction}中…` : authAction}
          </Button>
          <Button
            type="button"
            variant="ghost"
            className="w-full"
            disabled={busy}
            onClick={() => {
              setPasswordChanged(false);
              setRegistering(!registering);
              setRegisteredUsername("");
              setError("");
            }}
          >
            {registering ? "返回登录" : "注册新账号"}
          </Button>
        </form>
      </main>
    );

  if (account.must_change_password)
    return (
      <main className="grid min-h-dvh place-items-center px-4">
        <form
          className="w-full max-w-sm space-y-4 rounded-xl border p-6 shadow-sm"
          onSubmit={async (event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            if (form.get("password") !== form.get("confirm")) {
              setError("两次输入的密码不一致。");
              return;
            }
            setBusy(true);
            try {
              await api(
                "/api/auth/change-password",
                json("POST", { password: form.get("password") }),
              );
              request.current?.abort();
              setRegisteredUsername(account.username);
              setPasswordChanged(true);
              setAccount(null);
              setError("");
            } catch (error) {
              setError((error as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <h1 className="text-xl font-semibold">设置新密码</h1>
          <p className="text-sm break-all text-neutral-600">
            {account.username}，请将临时密码更换为 8 至 128 位的新密码。
          </p>
          <label className="block text-sm">
            新密码
            <Input
              type="password"
              name="password"
              autoComplete="new-password"
              required
              minLength={8}
              maxLength={128}
            />
          </label>
          <label className="block text-sm">
            确认新密码
            <Input
              type="password"
              name="confirm"
              autoComplete="new-password"
              required
              minLength={8}
              maxLength={128}
            />
          </label>
          {error && (
            <p
              role="alert"
              className="text-sm text-red-700"
            >
              {error}
            </p>
          )}
          <Button
            className="w-full"
            variant="brand"
            disabled={busy}
          >
            保存新密码
          </Button>
          <Button
            type="button"
            variant="ghost"
            onClick={logout}
          >
            退出
          </Button>
        </form>
      </main>
    );

  return (
    <main className="flex h-dvh flex-col">
      <header className="flex flex-wrap items-center gap-3 border-b bg-white px-4 py-3 sm:gap-5 sm:px-6">
        <Link
          href="/"
          className="flex items-center gap-2 text-lg font-semibold"
        >
          <LibraryBig className="size-6 text-[#2F6868]" />
          知微
        </Link>
        {!manage && (
          <div className="order-last flex w-full min-w-0 items-center gap-2 sm:order-none sm:w-auto">
            <select
              value={active?.id ?? ""}
              aria-label="选择知识库"
              className="h-9 min-w-0 flex-1 rounded-md border px-2 text-sm sm:max-w-56"
              onChange={(event) =>
                void setLocation({ kb: event.target.value, threadId: null })
              }
            >
              {!active && (
                <option
                  disabled
                  value=""
                >
                  选择知识库
                </option>
              )}
              {!!mine.length && (
                <optgroup label="我的知识库">
                  {mine.map((item) => (
                    <option
                      key={item.id}
                      value={item.id}
                    >
                      {item.name}
                    </option>
                  ))}
                </optgroup>
              )}
              {!!shared.length && (
                <optgroup label="共享知识库">
                  {shared.map((item) => (
                    <option
                      key={item.id}
                      value={item.id}
                    >
                      {item.name} · {item.owner_name}
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
            {active && (
              <span className="flex shrink-0 items-center gap-1 text-xs text-neutral-600">
                {active.visibility === "public" ? (
                  <>
                    <Globe2 className="size-3.5" />
                    {active.role === "viewer" ? "共享 · 只读" : "公开"}
                  </>
                ) : (
                  <>
                    <LockKeyhole className="size-3.5" />
                    {active.moderation_status === "suspended"
                      ? "已下架 · 私密"
                      : "私密"}
                  </>
                )}
              </span>
            )}
          </div>
        )}
        <nav className="ml-auto flex flex-wrap items-center gap-2 sm:gap-4">
          {account.system_role === "admin" && (
            <Button
              asChild
              size="sm"
              variant="ghost"
            >
              <Link href="/admin">
                <ShieldCheck />
                管理后台
              </Link>
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            asChild
          >
            {manage ? (
              <Link href={active ? `/?kb=${active.id}` : "/"}>
                <MessageSquare />
                智能问答
              </Link>
            ) : (
              <Link
                href={
                  active
                    ? `/knowledge-bases?kb=${active.id}`
                    : "/knowledge-bases"
                }
              >
                <BookOpen />
                知识库管理
              </Link>
            )}
          </Button>
          <span className="hidden max-w-32 truncate border-l pl-4 text-sm text-neutral-600 md:block">
            {account.username}
          </span>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void logout()}
          >
            <LogOut />
            退出
          </Button>
        </nav>
      </header>
      {error && (
        <p
          role="alert"
          className="px-4 py-2 text-sm text-red-700"
        >
          {error}
        </p>
      )}
      {manage ? (
        <LibraryManager
          key={account.id}
          mine={mine}
          shared={shared}
          refresh={refresh}
        />
      ) : active ? (
        <Thread
          key={`${account.id}/${active.id}`}
          knowledgeBase={active}
          conversationId={threadId}
          setConversation={(id) =>
            void setLocation({ kb: active.id, threadId: id })
          }
        />
      ) : (
        <div className="m-auto space-y-4 px-5 text-center">
          <p>
            {kb
              ? "知识库已删除或已停止共享，请重新选择。"
              : "创建自己的知识库，或查看其他人共享的资料。"}
          </p>
          <Button
            variant="brand"
            asChild
          >
            <Link href="/knowledge-bases">前往知识库管理</Link>
          </Button>
        </div>
      )}
    </main>
  );
}

export function WorkspacePage({ manage = false }: { manage?: boolean }) {
  return (
    <Suspense fallback={<main className="p-8">正在加载…</main>}>
      <Workspace manage={manage} />
    </Suspense>
  );
}
