"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BookUser, Gift, LayoutDashboard, Menu, MessageSquare, Puzzle, Settings, UserPlus, Users, X } from "lucide-react";
import { api } from "@/lib/api";
import type { StatusPayload } from "@/lib/types";

const NAV = [
  { href: "/", label: "概览", icon: LayoutDashboard },
  { href: "/messages/", label: "消息", icon: MessageSquare },
  { href: "/hongbao/", label: "红包", icon: Gift },
  { href: "/friends/", label: "好友", icon: UserPlus },
  { href: "/groups/", label: "群聊", icon: Users },
  { href: "/contacts/", label: "通讯录", icon: BookUser },
  { href: "/plugins/", label: "插件", icon: Puzzle },
  { href: "/settings/", label: "设置", icon: Settings },
];

function active(path: string, href: string) {
  if (href === "/") return path === "/";
  return path.startsWith(href.replace(/\/$/, ""));
}

function pageTitle(path: string) {
  const hit = NAV.find((item) => active(path, item.href));
  return hit?.label || "Wegram";
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname() || "/";
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const loginPage = path.startsWith("/login");
  const fillHeight = path.startsWith("/messages");

  useEffect(() => {
    const hash = (location.hash || "").replace(/^#/, "").split("?")[0];
    const map: Record<string, string> = {
      home: "/",
      messages: "/messages/",
      hongbao: "/hongbao/",
      friends: "/friends/",
      groups: "/groups/",
      contacts: "/contacts/",
      plugins: "/plugins/",
      settings: "/settings/",
    };
    const next = map[hash];
    if (!next) return;
    const here = location.pathname.replace(/\/$/, "") || "/";
    const target = next.replace(/\/$/, "") || "/";
    if (here === target) return;
    router.replace(next + location.search);
  }, [router]);

  const session = useQuery({
    queryKey: ["session"],
    queryFn: () => api<{ authenticated: boolean }>("/admin/api/session"),
    enabled: !loginPage,
  });
  const status = useQuery({
    queryKey: ["status"],
    queryFn: () => api<StatusPayload>("/admin/api/status"),
    enabled: !loginPage && !!session.data?.authenticated,
    refetchInterval: (query) => (query.state.data?.sync?.running ? 2000 : 15000),
  });
  const unread = useQuery({
    queryKey: ["unread-total"],
    queryFn: () => api<{ total: number }>("/admin/api/messages/unread"),
    enabled: !loginPage && !!session.data?.authenticated,
    refetchInterval: 20000,
  });

  useEffect(() => {
    if (!loginPage && session.data && !session.data.authenticated) {
      location.assign("/login/");
    }
  }, [loginPage, session.data]);

  if (loginPage) return <>{children}</>;

  const login = status.data?.login;
  const badge = login === "online" ? "在线" : login === "offline" ? "离线" : "未知";
  const badgeClass = login === "online" ? "bg-moss text-pine" : login === "offline" ? "bg-red-100 text-clay" : "bg-line text-muted";
  const syncing = !!status.data?.sync?.running;
  const syncMsg = status.data?.sync?.message || "正在同步通讯录与群名，请稍候…";
  const unreadTotal = unread.data?.total || 0;

  return (
    <div className="flex h-dvh md:grid md:grid-cols-[200px_1fr]">
      <aside className={`fixed inset-y-0 left-0 z-30 w-[200px] bg-pine-deep text-[#e7f0ea] transition-transform md:static md:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="flex h-12 items-center gap-2 px-4">
          <span className="grid h-7 w-7 place-items-center rounded-md bg-pine text-xs font-semibold text-white">W</span>
          <span className="font-[family-name:var(--font-source)] text-base">Wegram</span>
        </div>
        <nav className="px-2">
          {NAV.map((item) => {
            const Icon = item.icon;
            const on = active(path, item.href);
            const showUnread = item.href === "/messages/" && unreadTotal > 0;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setOpen(false)}
                className={`mb-0.5 flex items-center gap-2 rounded-md px-3 py-1.5 text-sm ${on ? "bg-white/12 text-white" : "text-[#c9ddd3] hover:bg-white/8"}`}
              >
                <Icon size={15} />
                <span className="flex-1">{item.label}</span>
                {showUnread && (
                  <span className="inline-grid min-w-[18px] place-items-center rounded-full bg-[#d94b3d] px-1.5 py-0.5 text-[10px] leading-none text-white">
                    {unreadTotal > 99 ? "99+" : unreadTotal}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      </aside>
      {open && <button className="fixed inset-0 z-20 bg-black/30 md:hidden" aria-label="关闭菜单" onClick={() => setOpen(false)} />}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center gap-3 border-b border-line bg-card/90 px-3 backdrop-blur md:px-5">
          <button className="rounded-md border border-line p-1.5 md:hidden" onClick={() => setOpen((v) => !v)} aria-label="菜单">
            {open ? <X size={15} /> : <Menu size={15} />}
          </button>
          <h1 className="text-[15px] font-medium leading-none tracking-wide text-ink">{pageTitle(path)}</h1>
          {syncing && <span className="hidden truncate text-xs text-pine sm:inline">{syncMsg}</span>}
          <div className="ml-auto flex items-center gap-2 text-sm">
            {status.data?.guard?.recovering && <span className="text-xs text-clay">自动恢复中</span>}
            <span className={`rounded-full px-2 py-0.5 text-xs ${badgeClass}`}>{badge}</span>
            <span className="hidden max-w-[140px] truncate text-xs text-muted lg:inline">{status.data?.wxid || ""}</span>
            <button
              className="rounded-md border border-line px-2.5 py-1 text-xs"
              onClick={async () => {
                await api("/admin/api/logout", { method: "POST" });
                location.assign("/login/");
              }}
            >
              退出
            </button>
          </div>
        </header>
        {syncing && (
          <div className="shrink-0 border-b border-line bg-moss px-3 py-1.5 text-xs text-pine md:px-5 sm:hidden">
            {syncMsg}
          </div>
        )}
        <main className={`min-h-0 flex-1 px-3 md:px-5 ${fillHeight ? "flex flex-col overflow-hidden py-2" : "overflow-auto py-3"}`}>
          {children}
        </main>
      </div>
    </div>
  );
}
