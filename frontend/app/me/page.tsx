"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, LogOut, Settings } from "lucide-react";
import { api, currentAccount, logout, setCurrentAccount } from "@/lib/api";
import type { AccountItem, StatusPayload } from "@/lib/types";
import { Avatar } from "@/components/avatar";
import { Badge, Body, Cell, CellGroup, IconTile, Page } from "@/components/ui";

export default function MePage() {
  const status = useQuery({ queryKey: ["status"], queryFn: () => api<StatusPayload>("/admin/api/status") });
  const data = status.data;
  const login = data?.login;
  const accounts = data?.accounts || [];
  const active = currentAccount() || data?.account || "";

  function switchAccount(id: string) {
    if (!id || id === active) return;
    setCurrentAccount(id);
    location.reload();
  }
  const badge = login === "online" ? "在线" : login === "offline" ? "离线" : "未知";
  const badgeCls = login === "online" ? "bg-moss text-pine" : login === "offline" ? "bg-[#fde8e8] text-clay" : "bg-[#f2f2f2] text-muted";

  return (
    <Page title="我">
      <Body>
        <div className="flex items-center gap-4 bg-card px-6 py-8 md:mt-4 md:rounded-lg md:border md:border-line">
          <Avatar src={data?.avatar} label={data?.wxid || "W"} size={64} />
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="truncate text-[20px] font-medium">Wegram</span>
              <span className={`shrink-0 rounded px-1.5 py-0.5 text-xs ${badgeCls}`}>{badge}</span>
            </div>
            <p className="mt-1 select-all truncate text-sm text-muted">微信号：{data?.wxid || "—"}</p>
            {data?.receiveMessages === false && <p className="mt-1 text-xs text-warn">仅插件模式，不收录新消息</p>}
          </div>
        </div>
        {accounts.length > 1 && (
          <CellGroup>
            {accounts.map((item: AccountItem) => (
              <Cell
                key={item.id}
                onClick={() => switchAccount(item.id)}
                label={item.wxid || "待扫码登录"}
                value={item.id === active ? "当前" : item.login === "online" ? "在线" : "切换"}
              />
            ))}
          </CellGroup>
        )}
        <CellGroup>
          <Cell
            href="/"
            icon={<IconTile bg="#07c160"><Activity size={18} /></IconTile>}
            label="运行状态与登录"
            value={login === "offline" ? <Badge count={1} dot /> : data?.guard?.recovering ? "恢复中" : undefined}
          />
          <Cell href="/settings/" icon={<IconTile bg="#2782d7"><Settings size={18} /></IconTile>} label="设置" />
        </CellGroup>
        <CellGroup>
          <Cell onClick={logout} icon={<IconTile bg="#888"><LogOut size={18} /></IconTile>} label="退出登录" chevron={false} />
        </CellGroup>
      </Body>
    </Page>
  );
}
