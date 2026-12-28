"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import {
  LibraryBig,
  LayoutDashboard,
  UsersRound,
  Folders,
  Files,
  ScrollText,
  ArrowLeft,
  LogOut,
} from "lucide-react";
import { api, type Account } from "@/lib/knowledge-api";
import { AdminId } from "@/lib/admin-api";
import "./admin.css";

const sections = [
  { path: "/admin", label: "数据概览", icon: LayoutDashboard },
  { path: "/admin/users", label: "用户管理", icon: UsersRound },
  { path: "/admin/knowledge-bases", label: "知识库管理", icon: Folders },
  { path: "/admin/documents", label: "文档与任务", icon: Files },
  { path: "/admin/audit", label: "系统日志", icon: ScrollText },
];

export default function AdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const [account, setAccount] = useState<Account>();
  const [error, setError] = useState("");
  useEffect(() => {
    const request = new AbortController();
    function check() {
      void api<Account>("/api/users/me", { signal: request.signal })
        .then((user) => {
          if (
            user.system_role !== "admin" ||
            user.must_change_password ||
            (account && user.id !== account.id)
          ) {
            window.location.replace("/");
          } else {
            setError("");
            if (!account) setAccount(user);
          }
        })
        .catch((err) => {
          if (request.signal.aborted) return;
          if (err.status === 401) window.location.replace("/");
          else setError("无法核对身份，请刷新后重试。");
        });
    }
    if (!account) check();
    const timer = window.setInterval(() => {
      if (!document.hidden) check();
    }, 15000);
    window.addEventListener("focus", check);
    return () => {
      request.abort();
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, [account]);

  if (!account || error)
    return <main className="p-8">{error || "正在核对管理员权限…"}</main>;
  return (
    <div className="admin-shell min-h-dvh bg-[#f5f7f7] text-[#172d30] lg:grid lg:grid-cols-[220px_1fr]">
      <aside className="flex flex-col border-b border-[#dfe6e5] bg-white p-4 lg:sticky lg:top-0 lg:h-dvh lg:border-r lg:border-b-0 lg:py-7">
        <div className="mb-4 flex items-center gap-2 px-2 lg:mb-10">
          <LibraryBig className="size-7 text-[#2F6868]" />
          <strong className="text-xl">知微</strong>
          <span className="border-l pl-2 text-sm text-neutral-600">
            管理后台
          </span>
          <Link
            href="/"
            className="ml-auto text-sm text-[#2F6868] lg:hidden"
          >
            返回用户端
          </Link>
        </div>
        <nav
          aria-label="管理后台"
          className="grid grid-cols-5 gap-0.5 lg:flex lg:flex-col lg:gap-1"
        >
          {sections.map(({ path, label, icon: Icon }) => (
            <Link
              key={path}
              href={path}
              aria-current={pathname === path ? "page" : undefined}
              className="flex flex-col items-center gap-1 rounded-lg py-2 text-xs font-medium text-[#4d6163] hover:bg-neutral-50 aria-[current=page]:bg-[#e5f2ee] aria-[current=page]:font-semibold aria-[current=page]:text-[#205d56] lg:flex-row lg:gap-3 lg:px-3 lg:py-3 lg:text-sm"
            >
              <Icon className="size-[18px]" />
              {label}
            </Link>
          ))}
        </nav>
        <Link
          href="/"
          className="mt-auto hidden items-center gap-3 border-t px-3 pt-5 text-sm text-[#2F6868] lg:flex"
        >
          <ArrowLeft className="size-4" />
          返回用户端
        </Link>
      </aside>
      <main className="mx-auto w-full max-w-[1500px] min-w-0 px-4 pb-10 sm:px-8 xl:px-11">
        <header className="flex items-center justify-between gap-2 py-6 lg:py-8">
          <h1 className="shrink-0 text-xl font-semibold tracking-tight sm:text-2xl">
            {sections.find((s) => s.path === pathname)?.label}
          </h1>
          <div className="flex min-w-0 items-center gap-3 text-sm">
            <span className="truncate text-[#50686a]">{account.username}</span>
            <button
              className="flex shrink-0 items-center gap-2 border-l pl-3"
              onClick={async () => {
                try {
                  await api("/api/auth/logout", { method: "POST" });
                  window.location.replace("/");
                } catch {
                  setError("退出失败，请刷新后重试。");
                }
              }}
            >
              <LogOut className="size-4" />
              退出
            </button>
          </div>
        </header>
        <AdminId.Provider value={account.id}>{children}</AdminId.Provider>
      </main>
    </div>
  );
}
