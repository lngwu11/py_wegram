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

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname() || "/";
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const loginPage = path.startsWith("/login");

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
    refetchInterval: 15000,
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

  return (
    <div className="min-h-full md:grid md:grid-cols-[220px_1fr]">
      <aside className={`fixed inset-y-0 left-0 z-30 w-[220px] bg-pine-deep text-[#e7f0ea] transition-transform md:static md:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="flex h-16 items-center gap-2 px-5">
          <span className="grid h-8 w-8 place-items-center rounded-md bg-pine text-sm font-semibold text-white">W</span>
          <span className="font-[family-name:var(--font-source)] text-lg">Wegram</span>
        </div>
        <nav className="px-3">
          {NAV.map((item) => {
            const Icon = item.icon;
            const on = active(path, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setOpen(false)}
                className={`mb-1 flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${on ? "bg-white/12 text-white" : "text-[#c9ddd3] hover:bg-white/8"}`}
              >
                <Icon size={16} />
                {item.label}
              </Link>
            );
          })}
        </nav>
      </aside>
      {open && <button className="fixed inset-0 z-20 bg-black/30 md:hidden" aria-label="关闭菜单" onClick={() => setOpen(false)} />}
      <div className="min-w-0">
        <header className="flex h-16 items-center gap-3 border-b border-line bg-card/80 px-4 backdrop-blur md:px-8">
          <button className="rounded-md border border-line p-2 md:hidden" onClick={() => setOpen((v) => !v)} aria-label="菜单">
            {open ? <X size={16} /> : <Menu size={16} />}
          </button>
          <div className="ml-auto flex items-center gap-3 text-sm">
            {status.data?.guard?.recovering && <span className="text-clay">正在自动恢复登录</span>}
            <span className={`rounded-full px-2 py-0.5 text-xs ${badgeClass}`}>{badge}</span>
            <span className="hidden text-muted sm:inline">{status.data?.wxid || ""}</span>
            <button
              className="rounded-md border border-line px-3 py-1.5"
              onClick={async () => {
                await api("/admin/api/logout", { method: "POST" });
                location.assign("/login/");
              }}
            >
              退出
            </button>
          </div>
        </header>
        <main className="px-4 py-6 md:px-8 md:py-8">{children}</main>
      </div>
    </div>
  );
}
