"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BookUser,
  Compass,
  Gift,
  LayoutDashboard,
  LogOut,
  MessageCircle,
  Puzzle,
  Settings,
  User,
  type LucideIcon,
} from "lucide-react";
import { api, currentAccount, logout, setCurrentAccount } from "@/lib/api";
import { markRouteChange } from "@/lib/nav";
import type { StatusPayload } from "@/lib/types";
import { Avatar } from "@/components/avatar";
import { Badge } from "@/components/ui";
import { ChromeContext } from "@/components/chrome";

type NavItem = { href: string; label: string; icon: LucideIcon; match: string[] };

const RAIL_TOP: NavItem[] = [
  { href: "/messages/", label: "消息", icon: MessageCircle, match: ["/messages"] },
  { href: "/contacts/", label: "通讯录", icon: BookUser, match: ["/contacts", "/friends", "/groups"] },
  { href: "/hongbao/", label: "红包", icon: Gift, match: ["/hongbao"] },
  { href: "/plugins/", label: "插件", icon: Puzzle, match: ["/plugins"] },
];

const RAIL_BOTTOM: NavItem[] = [
  { href: "/", label: "概览", icon: LayoutDashboard, match: ["/"] },
  { href: "/settings/", label: "设置", icon: Settings, match: ["/settings"] },
];

const TABS: NavItem[] = [
  { href: "/messages/", label: "消息", icon: MessageCircle, match: ["/messages"] },
  { href: "/contacts/", label: "通讯录", icon: BookUser, match: ["/contacts"] },
  { href: "/discover/", label: "发现", icon: Compass, match: ["/discover"] },
  { href: "/me/", label: "我", icon: User, match: ["/me"] },
];

function isActive(path: string, item: NavItem) {
  const clean = path.replace(/\/$/, "") || "/";
  return item.match.some((m) => (m === "/" ? clean === "/" : clean === m || clean.startsWith(m + "/")));
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname() || "/";
  const router = useRouter();
  const [hideTabs, setHideTabs] = useState(false);
  const chrome = useMemo(() => ({ setHideTabs }), []);
  const loginPage = path.startsWith("/login");

  useEffect(() => {
    markRouteChange();
  }, [path]);

  useEffect(() => {
    const saved = currentAccount();
    if (saved) setCurrentAccount(saved);
  }, []);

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
  const authed = !loginPage && !!session.data?.authenticated;
  const status = useQuery({
    queryKey: ["status"],
    queryFn: () => api<StatusPayload>("/admin/api/status"),
    enabled: authed,
    refetchInterval: (query) => (query.state.data?.sync?.running ? 2000 : 15000),
  });
  const unread = useQuery({
    queryKey: ["unread-total"],
    queryFn: () => api<{ total: number }>("/admin/api/messages/unread"),
    enabled: authed,
    refetchInterval: 20000,
  });
  const requests = useQuery({
    queryKey: ["friend-requests"],
    queryFn: () => api<{ items: unknown[] }>("/admin/api/friends/requests?status=pending"),
    enabled: authed,
    refetchInterval: 60000,
  });

  useEffect(() => {
    const next = status.data?.account || "";
    if (next && next !== currentAccount()) setCurrentAccount(next);
  }, [status.data?.account]);

  useEffect(() => {
    if (!loginPage && session.data && !session.data.authenticated) {
      location.assign("/login/");
    }
  }, [loginPage, session.data]);

  if (loginPage) return <>{children}</>;

  const login = status.data?.login;
  const dot = login === "online" ? "bg-pine" : login === "offline" ? "bg-clay" : "bg-[#b2b2b2]";
  const syncing = !!status.data?.sync?.running;
  const syncMsg = status.data?.sync?.message || "正在同步通讯录与群名，请稍候…";
  const recovering = !!status.data?.guard?.recovering;
  const badges: Record<string, number> = {
    "/messages/": unread.data?.total || 0,
    "/contacts/": requests.data?.items?.length || 0,
    "/me/": login === "offline" ? 1 : 0,
  };
  const showTabs = TABS.some((t) => isActive(path, t)) && !hideTabs;

  return (
    <ChromeContext.Provider value={chrome}>
      <div className="flex h-dvh overflow-hidden">
        <aside className="hidden w-[60px] shrink-0 flex-col items-center bg-pine-deep py-4 md:flex">
          <Link href="/" title={status.data?.wxid || "概览"} className="relative mb-5">
            <Avatar src={status.data?.avatar} label={status.data?.wxid || "W"} size={36} />
            <span className={`absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full border-2 border-pine-deep ${dot}`} />
          </Link>
          <nav className="flex flex-col items-center gap-1">
            {RAIL_TOP.map((item) => (
              <RailLink key={item.href} item={item} on={isActive(path, item)} badge={badges[item.href] || 0} />
            ))}
          </nav>
          <nav className="mt-auto flex flex-col items-center gap-1">
            {RAIL_BOTTOM.map((item) => (
              <RailLink key={item.href} item={item} on={isActive(path, item)} badge={0} />
            ))}
            <button title="退出登录" onClick={logout} className="grid h-11 w-11 place-items-center rounded-md text-[#979797] hover:text-[#d9d9d9]">
              <LogOut size={21} strokeWidth={1.7} />
            </button>
          </nav>
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          {(syncing || recovering) && (
            <div className="shrink-0 bg-[#fdf3d8] px-4 py-1.5 text-center text-xs text-[#8a6d1d]">
              {recovering ? "登录状态异常，正在自动恢复…" : syncMsg}
            </div>
          )}
          <main className="flex min-h-0 flex-1 flex-col">{children}</main>
          {showTabs && (
            <nav className="pb-safe shrink-0 border-t border-line bg-bar md:hidden">
              <div className="grid h-14 grid-cols-4">
                {TABS.map((item) => {
                  const on = isActive(path, item);
                  const Icon = item.icon;
                  const count = badges[item.href] || 0;
                  return (
                    <Link key={item.href} href={item.href} className={`flex flex-col items-center justify-center gap-0.5 text-[11px] ${on ? "text-pine" : "text-ink"}`}>
                      <span className="relative">
                        <Icon size={24} strokeWidth={on ? 2 : 1.6} fill={on ? "currentColor" : "none"} fillOpacity={on ? 0.15 : 0} />
                        {count > 0 && (
                          <span className="absolute -right-3 -top-1.5">
                            <Badge count={count} dot={item.href === "/me/"} />
                          </span>
                        )}
                      </span>
                      {item.label}
                    </Link>
                  );
                })}
              </div>
            </nav>
          )}
        </div>
      </div>
    </ChromeContext.Provider>
  );
}

function RailLink({ item, on, badge }: { item: NavItem; on: boolean; badge: number }) {
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      title={item.label}
      className={`relative grid h-11 w-11 place-items-center rounded-md ${on ? "text-pine" : "text-[#979797] hover:text-[#d9d9d9]"}`}
    >
      <Icon size={22} strokeWidth={on ? 2 : 1.7} />
      {badge > 0 && (
        <span className="absolute right-0 top-0.5">
          <Badge count={badge} />
        </span>
      )}
    </Link>
  );
}
