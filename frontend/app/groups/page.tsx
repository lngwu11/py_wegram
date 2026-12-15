"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { GroupRow } from "@/lib/types";

type Page<T> = { total: number; page: number; size: number; items: T[] };

export default function GroupsPage() {
  const client = useQueryClient();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<GroupRow | null>(null);
  const [remark, setRemark] = useState("");
  const query = useQuery({
    queryKey: ["groups", q, page],
    queryFn: () => api<Page<GroupRow>>(`/admin/api/groups?q=${encodeURIComponent(q)}&page=${page}&size=50`),
  });
  const members = useQuery({
    queryKey: ["members", open?.id],
    enabled: !!open,
    queryFn: () => api<{ total: number; items: { displayname?: string; nickname?: string; username: string }[] }>(
      "/admin/api/groups/members?id=" + encodeURIComponent(open!.id)
    ),
  });

  return (
    <div>
      <h1 className="font-[family-name:var(--font-source)] text-3xl">群聊</h1>
      <div className="mt-4 flex flex-wrap gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="群名、备注或群 id" className="rounded-lg border border-line bg-white px-3 py-2 text-sm" />
        <button className="rounded-lg border border-line px-3 py-2 text-sm" onClick={() => { setPage(1); client.invalidateQueries({ queryKey: ["groups"] }); }}>搜索</button>
        <button className="rounded-lg bg-pine px-3 py-2 text-sm text-white" onClick={async () => {
          const result = await api<{ updated?: number; message?: string }>("/admin/api/groups/sync-names", { method: "POST", body: "{}" });
          toast.success(result.updated ? `已更新 ${result.updated} 个群名` : (result.message || "没有更新"));
          client.invalidateQueries({ queryKey: ["groups"] });
        }}>同步群名</button>
      </div>
      <p className="mt-3 text-sm text-muted">共 {query.data?.total || 0} 个群</p>
      <div className="mt-3 overflow-auto rounded-2xl border border-line bg-card">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-muted"><tr><th className="px-4 py-3">群名</th><th>群备注</th><th>人数</th><th>群 id</th><th></th></tr></thead>
          <tbody>
            {(query.data?.items || []).map((item) => (
              <tr key={item.id} className="border-t border-line">
                <td className="px-4 py-3">{item.groupName || "未同步"}</td>
                <td>{item.customName || "无"}</td>
                <td>{item.count}</td>
                <td className="max-w-40 truncate text-muted">{item.id}</td>
                <td className="pr-4 text-right"><button className="text-pine" onClick={() => { setOpen(item); setRemark(item.customName || ""); }}>成员 / 备注</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex gap-2 text-sm">
        <button disabled={page <= 1} className="rounded-md border border-line px-3 py-1" onClick={() => setPage((p) => p - 1)}>上一页</button>
        <button disabled={(query.data?.items.length || 0) < 50} className="rounded-md border border-line px-3 py-1" onClick={() => setPage((p) => p + 1)}>下一页</button>
      </div>
      {open && (
        <div className="fixed inset-0 z-40 flex justify-end bg-black/30" onClick={() => setOpen(null)}>
          <aside className="h-full w-full max-w-md overflow-auto bg-card p-5" onClick={(e) => e.stopPropagation()}>
            <h2 className="font-[family-name:var(--font-source)] text-2xl">{open.groupName || open.id}</h2>
            <label className="mt-4 block text-xs text-muted">群备注</label>
            <div className="mt-1 flex gap-2">
              <input value={remark} onChange={(e) => setRemark(e.target.value)} className="flex-1 rounded-lg border border-line px-3 py-2 text-sm" />
              <button className="rounded-lg bg-pine px-3 text-sm text-white" onClick={async () => {
                try {
                  await api("/admin/api/groups/profile", { method: "PUT", body: JSON.stringify({ id: open.id, customName: remark }) });
                  toast.success("群备注已写入");
                  client.invalidateQueries({ queryKey: ["groups"] });
                } catch (error) {
                  toast.error(error instanceof Error ? error.message : "写入失败");
                }
              }}>保存</button>
            </div>
            <p className="mt-5 text-sm text-muted">成员 {members.data?.total || 0}</p>
            <ul className="mt-2 space-y-2 text-sm">
              {(members.data?.items || []).map((m) => (
                <li key={m.username} className="rounded-lg border border-line px-3 py-2">
                  <strong>{m.displayname || m.nickname || m.username}</strong>
                  <div className="text-xs text-muted">{m.nickname} · {m.username}</div>
                </li>
              ))}
            </ul>
          </aside>
        </div>
      )}
    </div>
  );
}
