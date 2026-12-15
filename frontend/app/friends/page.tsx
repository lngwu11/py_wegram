"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";

type RequestItem = {
  id: number;
  created_at: number;
  from_wxid: string;
  from_nickname: string;
  content: string;
  scene: number;
  status: string;
};

export default function FriendsPage() {
  const client = useQueryClient();
  const [keyword, setKeyword] = useState("");
  const [verify, setVerify] = useState("你好");
  const [searchHit, setSearchHit] = useState<{ v1?: string; v2?: string; nick?: string; tip?: string } | null>(null);
  const requests = useQuery({
    queryKey: ["friend-requests"],
    queryFn: () => api<{ items: RequestItem[] }>("/admin/api/friends/requests?status=pending"),
  });

  function pickSearch(data: unknown) {
    const root = (data || {}) as Record<string, unknown>;
    const list = (root.ContactList || root.contactList || root.UserNameList || []) as unknown[];
    const first = (Array.isArray(list) ? list[0] : root) as Record<string, unknown> | undefined;
    if (!first || typeof first !== "object") {
      setSearchHit({ tip: "未找到用户" });
      return;
    }
    const userName = first.UserName as { string?: string } | string | undefined;
    const nick = first.NickName as { string?: string } | string | undefined;
    const v1 = typeof userName === "string" ? userName : userName?.string || String(first.UserName || "");
    const v2 = String(first.AntispamTicket || first.antispamTicket || "");
    const nickname = typeof nick === "string" ? nick : nick?.string || "";
    setSearchHit({ v1, v2, nick: nickname, tip: v1 ? "" : "结果缺少用户标识" });
  }

  return (
    <div>
      <h1 className="font-[family-name:var(--font-source)] text-3xl">好友</h1>
      <p className="mt-1 text-sm text-muted">处理好友申请，搜索并发送好友请求。</p>

      <section className="mt-6 rounded-2xl border border-line bg-card p-5">
        <h2 className="text-sm font-medium text-muted">待处理申请</h2>
        <ul className="mt-3 space-y-2">
          {(requests.data?.items || []).map((item) => (
            <li key={item.id} className="flex flex-wrap items-center gap-3 rounded-lg border border-line px-3 py-2 text-sm">
              <div className="min-w-0 flex-1">
                <strong>{item.from_nickname || item.from_wxid}</strong>
                <div className="text-xs text-muted">{item.from_wxid} · {item.content || "无验证信息"}</div>
              </div>
              <button className="rounded-lg bg-pine px-3 py-1.5 text-white" onClick={async () => {
                try {
                  await api("/admin/api/friends/pass", { method: "POST", body: JSON.stringify({ id: item.id }) });
                  toast.success("已通过");
                  client.invalidateQueries({ queryKey: ["friend-requests"] });
                } catch (error) {
                  toast.error(error instanceof Error ? error.message : "通过失败");
                }
              }}>通过</button>
              <button className="rounded-lg border border-line px-3 py-1.5" onClick={async () => {
                await api("/admin/api/friends/ignore", { method: "POST", body: JSON.stringify({ id: item.id }) });
                client.invalidateQueries({ queryKey: ["friend-requests"] });
              }}>忽略</button>
            </li>
          ))}
          {!requests.data?.items?.length && <p className="text-sm text-muted">暂无待处理申请</p>}
        </ul>
      </section>

      <section className="mt-4 rounded-2xl border border-line bg-card p-5">
        <h2 className="text-sm font-medium text-muted">搜索并添加</h2>
        <div className="mt-3 flex flex-wrap gap-2">
          <input value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder="微信号 / 手机号" className="rounded-lg border border-line px-3 py-2 text-sm" />
          <input value={verify} onChange={(e) => setVerify(e.target.value)} placeholder="验证信息" className="rounded-lg border border-line px-3 py-2 text-sm" />
          <button className="rounded-lg border border-line px-3 py-2 text-sm" onClick={async () => {
            try {
              const result = await api<{ data: unknown }>("/admin/api/friends/search", { method: "POST", body: JSON.stringify({ keyword }) });
              pickSearch(result.data);
            } catch (error) {
              toast.error(error instanceof Error ? error.message : "搜索失败");
            }
          }}>搜索</button>
          <button className="rounded-lg bg-pine px-3 py-2 text-sm text-white" disabled={!searchHit?.v1} onClick={async () => {
            try {
              await api("/admin/api/friends/add", {
                method: "POST",
                body: JSON.stringify({ v1: searchHit?.v1, v2: searchHit?.v2 || "", verify, scene: 3 }),
              });
              toast.success("好友申请已发送");
            } catch (error) {
              toast.error(error instanceof Error ? error.message : "发送失败");
            }
          }}>发送申请</button>
        </div>
        {searchHit && (
          <p className="mt-3 text-sm text-muted">
            {searchHit.tip || `找到 ${searchHit.nick || searchHit.v1}`}
          </p>
        )}
      </section>
    </div>
  );
}
