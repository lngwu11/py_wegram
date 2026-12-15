"use client";

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { Avatar } from "@/components/avatar";
import type { GroupRow } from "@/lib/types";

type Page<T> = { total: number; page: number; size: number; items: T[] };

export default function GroupsPage() {
  const client = useQueryClient();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<GroupRow | null>(null);
  const [announce, setAnnounce] = useState("");
  const [groupName, setGroupName] = useState("");
  const [invite, setInvite] = useState("");
  const [kick, setKick] = useState("");
  const [syncing, setSyncing] = useState(false);
  const query = useQuery({
    queryKey: ["groups", q, page],
    queryFn: () => api<Page<GroupRow>>(`/admin/api/groups?q=${encodeURIComponent(q)}&page=${page}&size=50`),
  });
  const members = useQuery({
    queryKey: ["members", open?.id],
    enabled: !!open,
    queryFn: () => api<{ total: number; items: { displayname?: string; nickname?: string; username: string; avatar?: string }[] }>(
      "/admin/api/groups/members?id=" + encodeURIComponent(open!.id)
    ),
  });
  const detail = useQuery({
    queryKey: ["group-detail", open?.id],
    enabled: !!open,
    queryFn: () => api<{ announcement?: string }>("/admin/api/groups/detail?id=" + encodeURIComponent(open!.id)),
  });

  useEffect(() => {
    if (!open) return;
    setGroupName(open.groupName || "");
    setAnnounce(detail.data?.announcement || "");
  }, [open, detail.data]);

  return (
    <div>
      <div className="flex flex-wrap gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="群名、自定义群名或群 id" className="rounded-lg border border-line bg-white px-3 py-2 text-sm" />
        <button className="rounded-lg border border-line px-3 py-2 text-sm" onClick={() => { setPage(1); client.invalidateQueries({ queryKey: ["groups"] }); }}>搜索</button>
        <button disabled={syncing} className="rounded-lg bg-pine px-3 py-2 text-sm text-white" onClick={async () => {
          if (syncing) return;
          setSyncing(true);
          const tip = toast.loading("正在同步群名，请稍候…");
          try {
            const result = await api<{ updated?: number; message?: string }>("/admin/api/groups/sync-names", { method: "POST", body: "{}" });
            toast.success(result.updated ? `已同步 ${result.updated} 个群` : (result.message || "没有更新"), { id: tip });
            client.invalidateQueries({ queryKey: ["groups"] });
          } catch (error) {
            toast.error(error instanceof Error ? error.message : "同步失败", { id: tip });
          } finally {
            setSyncing(false);
          }
        }}>{syncing ? "同步中…" : "同步群名"}</button>
      </div>
      <p className="mt-2 text-sm text-muted">共 {query.data?.total || 0} 个群。自定义群名来自微信里的群备注。</p>
      <div className="mt-2 overflow-auto rounded-xl border border-line bg-card">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-muted">
            <tr>
              <th className="w-12 px-4 py-3"></th>
              <th>群名</th>
              <th>自定义群名</th>
              <th>人数</th>
              <th>群 id</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {(query.data?.items || []).map((item) => {
              const label = item.customName || item.groupName || item.id;
              return (
                <tr key={item.id} className="border-t border-line">
                  <td className="px-4 py-2"><Avatar src={item.avatar} label={label} size={36} /></td>
                  <td className="py-3">{item.groupName || "未同步"}</td>
                  <td>{item.customName || "无"}</td>
                  <td>{item.count}</td>
                  <td className="max-w-40 truncate text-muted">{item.id}</td>
                  <td className="pr-4 text-right"><button className="text-pine" onClick={() => setOpen(item)}>管理</button></td>
                </tr>
              );
            })}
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
            <div className="flex items-start gap-3">
              <Avatar src={open.avatar} label={open.customName || open.groupName || open.id} size={48} />
              <div className="min-w-0">
                <h2 className="font-[family-name:var(--font-source)] text-2xl">{open.customName || open.groupName || open.id}</h2>
                {open.customName && open.groupName && <p className="mt-1 text-sm text-muted">{open.groupName}</p>}
              </div>
            </div>

            <label className="mt-5 block text-xs text-muted">群名称（全员可见）</label>
            <div className="mt-1 flex gap-2">
              <input value={groupName} onChange={(e) => setGroupName(e.target.value)} className="flex-1 rounded-lg border border-line px-3 py-2 text-sm" />
              <button className="rounded-lg bg-pine px-3 text-sm text-white" onClick={async () => {
                try {
                  await api("/admin/api/groups/name", { method: "PUT", body: JSON.stringify({ id: open.id, name: groupName }) });
                  toast.success("群名已更新");
                  client.invalidateQueries({ queryKey: ["groups"] });
                } catch (error) {
                  toast.error(error instanceof Error ? error.message : "更新失败");
                }
              }}>保存</button>
            </div>

            <label className="mt-4 block text-xs text-muted">群公告</label>
            <textarea value={announce} onChange={(e) => setAnnounce(e.target.value)} rows={4} className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-sm" />
            <button className="mt-2 rounded-lg bg-pine px-3 py-1.5 text-sm text-white" onClick={async () => {
              try {
                await api("/admin/api/groups/announcement", { method: "PUT", body: JSON.stringify({ id: open.id, content: announce }) });
                toast.success("公告已更新");
              } catch (error) {
                toast.error(error instanceof Error ? error.message : "更新失败");
              }
            }}>保存公告</button>

            <label className="mt-4 block text-xs text-muted">邀请成员（wxid，逗号分隔）</label>
            <div className="mt-1 flex gap-2">
              <input value={invite} onChange={(e) => setInvite(e.target.value)} className="flex-1 rounded-lg border border-line px-3 py-2 text-sm" />
              <button className="rounded-lg border border-line px-3 text-sm" onClick={async () => {
                try {
                  await api("/admin/api/groups/invite", { method: "POST", body: JSON.stringify({ id: open.id, wxids: invite }) });
                  toast.success("已发送邀请");
                  setInvite("");
                  client.invalidateQueries({ queryKey: ["members", open.id] });
                } catch (error) {
                  toast.error(error instanceof Error ? error.message : "邀请失败");
                }
              }}>邀请</button>
            </div>

            <label className="mt-4 block text-xs text-muted">移除成员（wxid，逗号分隔）</label>
            <div className="mt-1 flex gap-2">
              <input value={kick} onChange={(e) => setKick(e.target.value)} className="flex-1 rounded-lg border border-line px-3 py-2 text-sm" />
              <button className="rounded-lg border border-line px-3 text-sm text-clay" onClick={async () => {
                try {
                  await api("/admin/api/groups/kick", { method: "POST", body: JSON.stringify({ id: open.id, wxids: kick }) });
                  toast.success("已移除");
                  setKick("");
                  client.invalidateQueries({ queryKey: ["members", open.id] });
                } catch (error) {
                  toast.error(error instanceof Error ? error.message : "移除失败");
                }
              }}>移除</button>
            </div>

            <p className="mt-5 text-sm text-muted">成员 {members.data?.total || 0}</p>
            <ul className="mt-2 space-y-2 text-sm">
              {(members.data?.items || []).map((m) => {
                const label = m.displayname || m.nickname || m.username;
                return (
                  <li key={m.username} className="flex items-center gap-3 rounded-lg border border-line px-3 py-2">
                    <Avatar src={m.avatar} label={label} size={32} />
                    <div className="min-w-0">
                      <strong className="block truncate">{label}</strong>
                      <div className="truncate text-xs text-muted">{m.nickname} · {m.username}</div>
                    </div>
                  </li>
                );
              })}
            </ul>
          </aside>
        </div>
      )}
    </div>
  );
}
