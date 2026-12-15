"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { Avatar } from "@/components/avatar";
import type { Contact } from "@/lib/types";

type Page = { total: number; items: Contact[] };
type Label = { id: string; name: string };

function nickName(item: Contact) {
  const nick = (item.nickname || "").trim();
  if (nick) return nick;
  const name = (item.name || "").trim();
  const alias = (item.alias || "").trim();
  // 旧数据可能没有 nickname：name 若等于备注则不可靠，退回 wxid
  if (name && name !== alias) return name;
  return item.wxId;
}

function remarkName(item: Contact) {
  const alias = (item.alias || "").trim();
  if (!alias) return "";
  const nick = nickName(item);
  // 与昵称相同则不算自定义备注
  if (alias === nick) return "";
  return alias;
}

export default function ContactsPage() {
  const client = useQueryClient();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [kind, setKind] = useState<"all" | "person" | "group">("all");
  const [recv, setRecv] = useState<"all" | "yes" | "no">("all");
  const [label, setLabel] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [remarkWxid, setRemarkWxid] = useState("");
  const [remarkText, setRemarkText] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [syncing, setSyncing] = useState(false);
  const labels = useQuery({
    queryKey: ["labels"],
    queryFn: () => api<{ items: Label[] }>("/admin/api/labels"),
  });
  const query = useQuery({
    queryKey: ["contacts", q, page, label],
    queryFn: () => api<Page>(`/admin/api/contacts?q=${encodeURIComponent(q)}&page=${page}&size=50&label=${encodeURIComponent(label)}`),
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

  async function syncContacts() {
    if (syncing) return;
    setSyncing(true);
    const tip = toast.loading("正在同步通讯录，请稍候…");
    try {
      const result = await api<{ total?: number; message?: string }>("/admin/api/contacts/sync", { method: "POST", body: "{}" });
      toast.success(result.total ? `同步 ${result.total} 人` : (result.message || "没有更新"), { id: tip });
      client.invalidateQueries({ queryKey: ["contacts"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "同步失败", { id: tip });
    } finally {
      setSyncing(false);
    }
  }

  return (
    <div>
      <div className="flex flex-wrap gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="按名称搜索" className="rounded-lg border border-line bg-white px-3 py-2 text-sm" />
        <select value={kind} onChange={(e) => setKind(e.target.value as typeof kind)} className="rounded-lg border border-line bg-white px-2 text-sm">
          <option value="all">全部类型</option><option value="person">个人</option><option value="group">群</option>
        </select>
        <select value={recv} onChange={(e) => setRecv(e.target.value as typeof recv)} className="rounded-lg border border-line bg-white px-2 text-sm">
          <option value="all">接收不限</option><option value="yes">接收</option><option value="no">不接收</option>
        </select>
        <select value={label} onChange={(e) => { setLabel(e.target.value); setPage(1); }} className="rounded-lg border border-line bg-white px-2 text-sm">
          <option value="">全部标签</option>
          {(labels.data?.items || []).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
        <button className="rounded-lg border border-line px-3 py-2 text-sm" onClick={() => { setPage(1); client.invalidateQueries({ queryKey: ["contacts"] }); }}>搜索</button>
        <button disabled={syncing} className="rounded-lg bg-pine px-3 py-2 text-sm text-white" onClick={syncContacts}>
          {syncing ? "同步中…" : "同步通讯录"}
        </button>
      </div>
      <div className="mt-3 flex flex-wrap gap-2 text-sm">
        <input value={newLabel} onChange={(e) => setNewLabel(e.target.value)} placeholder="新标签名" className="rounded-lg border border-line px-3 py-1.5" />
        <button className="rounded-lg border border-line px-3 py-1.5" onClick={async () => {
          try {
            await api("/admin/api/labels", { method: "POST", body: JSON.stringify({ name: newLabel }) });
            toast.success("标签已创建");
            setNewLabel("");
            client.invalidateQueries({ queryKey: ["labels"] });
          } catch (error) {
            toast.error(error instanceof Error ? error.message : "创建失败");
          }
        }}>新建标签</button>
      </div>
      {!!picked.length && (
        <div className="mt-3 flex flex-wrap gap-2 text-sm">
          <span className="text-muted">已选 {picked.length}</span>
          <button className="text-pine" onClick={() => setReceive(picked, true)}>设为接收</button>
          <button className="text-clay" onClick={() => setReceive(picked, false)}>取消接收</button>
          {(labels.data?.items || []).map((item) => (
            <button key={item.id} className="text-pine" onClick={async () => {
              try {
                await api("/admin/api/labels/members", { method: "PUT", body: JSON.stringify({ labelId: item.id, wxids: picked }) });
                toast.success(`已加入标签 ${item.name}`);
                client.invalidateQueries({ queryKey: ["contacts"] });
              } catch (error) {
                toast.error(error instanceof Error ? error.message : "更新失败");
              }
            }}>加入「{item.name}」</button>
          ))}
        </div>
      )}
      <div className="mt-2 overflow-auto rounded-xl border border-line bg-card">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-muted">
            <tr>
              <th className="px-4 py-3"></th>
              <th className="w-12"></th>
              <th>名称</th>
              <th>备注</th>
              <th>wxid</th>
              <th>标签</th>
              <th>类型</th>
              <th>接收</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const remark = remarkName(item);
              const nick = nickName(item);
              return (
                <tr key={item.wxId} className="border-t border-line">
                  <td className="px-4"><input type="checkbox" checked={picked.includes(item.wxId)} onChange={(e) => setPicked((prev) => e.target.checked ? [...prev, item.wxId] : prev.filter((id) => id !== item.wxId))} /></td>
                  <td className="py-2 pr-1"><Avatar src={item.avatar} label={nick} size={32} /></td>
                  <td className="py-3">{nick}</td>
                  <td>{remark || "—"}</td>
                  <td className="text-muted">{item.wxId}</td>
                  <td className="text-muted">{item.labelIds || "—"}</td>
                  <td>{item.isGroup ? "群" : "个人"}</td>
                  <td><input type="checkbox" checked={!!item.isReceive} onChange={(e) => setReceive([item.wxId], e.target.checked)} /></td>
                  <td className="pr-4 text-right">
                    {!item.isGroup && (
                      <button className="text-pine" onClick={() => { setRemarkWxid(item.wxId); setRemarkText(item.alias || ""); }}>改备注</button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex gap-2 text-sm">
        <button disabled={page <= 1} className="rounded-md border border-line px-3 py-1" onClick={() => setPage((p) => p - 1)}>上一页</button>
        <span className="text-muted">共 {query.data?.total || 0}</span>
        <button disabled={(query.data?.items.length || 0) < 50} className="rounded-md border border-line px-3 py-1" onClick={() => setPage((p) => p + 1)}>下一页</button>
      </div>
      {remarkWxid && (
        <div className="fixed inset-0 z-40 grid place-items-center bg-black/30" onClick={() => setRemarkWxid("")}>
          <div className="w-full max-w-sm rounded-2xl bg-card p-5" onClick={(e) => e.stopPropagation()}>
            <h2 className="text-lg">修改好友备注</h2>
            <p className="mt-1 text-xs text-muted">{remarkWxid}</p>
            <input value={remarkText} onChange={(e) => setRemarkText(e.target.value)} className="mt-3 w-full rounded-lg border border-line px-3 py-2 text-sm" />
            <div className="mt-4 flex justify-end gap-2">
              <button className="rounded-lg border border-line px-3 py-1.5 text-sm" onClick={() => setRemarkWxid("")}>取消</button>
              <button className="rounded-lg bg-pine px-3 py-1.5 text-sm text-white" onClick={async () => {
                try {
                  await api("/admin/api/friends/remark", { method: "POST", body: JSON.stringify({ wxid: remarkWxid, remark: remarkText }) });
                  toast.success("备注已更新");
                  setRemarkWxid("");
                  client.invalidateQueries({ queryKey: ["contacts"] });
                } catch (error) {
                  toast.error(error instanceof Error ? error.message : "更新失败");
                }
              }}>保存</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
