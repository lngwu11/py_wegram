"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { Contact } from "@/lib/types";

type Page = { total: number; items: Contact[] };

export default function ContactsPage() {
  const client = useQueryClient();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [kind, setKind] = useState<"all" | "person" | "group">("all");
  const [recv, setRecv] = useState<"all" | "yes" | "no">("all");
  const [picked, setPicked] = useState<string[]>([]);
  const query = useQuery({
    queryKey: ["contacts", q, page],
    queryFn: () => api<Page>(`/admin/api/contacts?q=${encodeURIComponent(q)}&page=${page}&size=50`),
  });
  const items = (query.data?.items || []).filter((item) => {
    if (kind === "person" && item.isGroup) return false;
    if (kind === "group" && !item.isGroup) return false;
    if (recv === "yes" && !item.isReceive) return false;
    if (recv === "no" && item.isReceive) return false;
    return true;
  });

  async function setReceive(wxids: string[], isReceive: boolean) {
    await Promise.all(wxids.map((wxid) => api("/admin/api/contacts/" + encodeURIComponent(wxid), {
      method: "PUT",
      body: JSON.stringify({ isReceive }),
    })));
    toast.success(isReceive ? "已设为接收" : "已取消接收");
    setPicked([]);
    client.invalidateQueries({ queryKey: ["contacts"] });
  }

  return (
    <div>
      <h1 className="font-[family-name:var(--font-source)] text-3xl">通讯录</h1>
      <div className="mt-4 flex flex-wrap gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="按名称搜索" className="rounded-lg border border-line bg-white px-3 py-2 text-sm" />
        <select value={kind} onChange={(e) => setKind(e.target.value as typeof kind)} className="rounded-lg border border-line bg-white px-2 text-sm">
          <option value="all">全部类型</option><option value="person">个人</option><option value="group">群</option>
        </select>
        <select value={recv} onChange={(e) => setRecv(e.target.value as typeof recv)} className="rounded-lg border border-line bg-white px-2 text-sm">
          <option value="all">接收不限</option><option value="yes">接收</option><option value="no">不接收</option>
        </select>
        <button className="rounded-lg border border-line px-3 py-2 text-sm" onClick={() => { setPage(1); client.invalidateQueries({ queryKey: ["contacts"] }); }}>搜索</button>
        <button className="rounded-lg bg-pine px-3 py-2 text-sm text-white" onClick={async () => {
          const result = await api<{ total?: number; message?: string }>("/admin/api/contacts/sync", { method: "POST", body: "{}" });
          toast.success(result.total ? `同步 ${result.total} 人` : (result.message || "没有更新"));
          client.invalidateQueries({ queryKey: ["contacts"] });
        }}>同步通讯录</button>
      </div>
      {!!picked.length && (
        <div className="mt-3 flex gap-2 text-sm">
          <span className="text-muted">已选 {picked.length}</span>
          <button className="text-pine" onClick={() => setReceive(picked, true)}>设为接收</button>
          <button className="text-clay" onClick={() => setReceive(picked, false)}>取消接收</button>
        </div>
      )}
      <div className="mt-3 overflow-auto rounded-2xl border border-line bg-card">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-muted"><tr><th className="px-4 py-3"></th><th>名称</th><th>wxid</th><th>类型</th><th>接收</th></tr></thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.wxId} className="border-t border-line">
                <td className="px-4"><input type="checkbox" checked={picked.includes(item.wxId)} onChange={(e) => setPicked((prev) => e.target.checked ? [...prev, item.wxId] : prev.filter((id) => id !== item.wxId))} /></td>
                <td className="py-3">{item.name || item.wxId}</td>
                <td className="text-muted">{item.wxId}</td>
                <td>{item.isGroup ? "群" : "个人"}</td>
                <td><input type="checkbox" checked={!!item.isReceive} onChange={(e) => setReceive([item.wxId], e.target.checked)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex gap-2 text-sm">
        <button disabled={page <= 1} className="rounded-md border border-line px-3 py-1" onClick={() => setPage((p) => p - 1)}>上一页</button>
        <span className="text-muted">共 {query.data?.total || 0}</span>
        <button disabled={(query.data?.items.length || 0) < 50} className="rounded-md border border-line px-3 py-1" onClick={() => setPage((p) => p + 1)}>下一页</button>
      </div>
    </div>
  );
}
