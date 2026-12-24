"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { UserPlus } from "lucide-react";
import { api } from "@/lib/api";
import { listTime } from "@/lib/nav";
import { Avatar } from "@/components/avatar";
import { ContactsSwitch } from "@/components/contacts-switch";
import { Empty, PageHeader, btnPrimary, inputCls, pageWidthCls } from "@/components/ui";

type RequestItem = {
  id: number;
  created_at: number;
  from_wxid: string;
  from_nickname: string;
  content: string;
  scene: number;
  status: string;
};

type Hit = { v1?: string; v2?: string; nick?: string; tip?: string };

export default function FriendsPage() {
  const client = useQueryClient();
  const requests = useQuery({
    queryKey: ["friend-requests"],
    queryFn: () => api<{ items: RequestItem[] }>("/admin/api/friends/requests?status=pending"),
  });
  const list = requests.data?.items || [];

  async function pass(item: RequestItem) {
    try {
      await api("/admin/api/friends/pass", { method: "POST", body: JSON.stringify({ id: item.id }) });
      toast.success("已通过");
      client.invalidateQueries({ queryKey: ["friend-requests"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "通过失败");
    }
  }

  async function ignore(item: RequestItem) {
    try {
      await api("/admin/api/friends/ignore", { method: "POST", body: JSON.stringify({ id: item.id }) });
      client.invalidateQueries({ queryKey: ["friend-requests"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "操作失败");
    }
  }

  const requestList = (
    <div className="bg-card md:bg-transparent">
      {list.map((item) => {
        const name = item.from_nickname || item.from_wxid;
        return (
          <div key={item.id} className="flex items-center gap-3 pl-4 md:pl-3">
            <Avatar label={name} size={40} />
            <div className="flex min-w-0 flex-1 items-center gap-2 border-b border-line py-3 pr-4 md:border-0 md:pr-3">
              <div className="min-w-0 flex-1">
                <div className="truncate text-[16px] md:text-[14px]">{name}</div>
                <div className="truncate text-xs text-[#9b9b9b]">{item.content || "无验证信息"}</div>
                <div className="truncate text-[11px] text-[#b2b2b2]">{listTime(item.created_at)}</div>
              </div>
              <button className="shrink-0 rounded-md bg-pine px-3 py-1 text-sm text-white" onClick={() => pass(item)}>接受</button>
              <button className="shrink-0 px-1 text-sm text-muted" onClick={() => ignore(item)}>忽略</button>
            </div>
          </div>
        );
      })}
      {!list.length && <Empty>{requests.isLoading ? "加载中…" : "暂无待处理申请"}</Empty>}
    </div>
  );

  return (
    <div className="flex min-h-0 flex-1">
      <aside className="hidden min-h-0 w-[300px] shrink-0 flex-col border-r border-line bg-[#f7f7f7] md:flex">
        <div className="flex h-14 shrink-0 items-center px-4 text-[15px] font-medium">新的朋友</div>
        <ContactsSwitch active="friends" badge={list.length} />
        <div className="min-h-0 flex-1 overflow-auto">{requestList}</div>
      </aside>
      <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-paper md:bg-chat">
        <PageHeader title={<><span className="md:hidden">新的朋友</span><span className="hidden md:inline">添加朋友</span></>} backHref="/contacts/" className="md:bg-chat" />
        <div className="min-h-0 flex-1 overflow-auto">
          <div className={`${pageWidthCls} md:px-6 md:py-8`}>
            <AddFriend />
            <div className="md:hidden">
              <h2 className="px-4 pb-1.5 pt-4 text-[13px] text-muted">待处理申请</h2>
              {requestList}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}

function AddFriend() {
  const [keyword, setKeyword] = useState("");
  const [verify, setVerify] = useState("你好");
  const [hit, setHit] = useState<Hit | null>(null);
  const [searching, setSearching] = useState(false);

  function pickSearch(data: unknown) {
    const root = (data || {}) as Record<string, unknown>;
    const found = (root.ContactList || root.contactList || root.UserNameList || []) as unknown[];
    const first = (Array.isArray(found) ? found[0] : root) as Record<string, unknown> | undefined;
    if (!first || typeof first !== "object") {
      setHit({ tip: "未找到用户" });
      return;
    }
    const userName = first.UserName as { string?: string } | string | undefined;
    const nick = first.NickName as { string?: string } | string | undefined;
    const v1 = typeof userName === "string" ? userName : userName?.string || String(first.UserName || "");
    const v2 = String(first.AntispamTicket || first.antispamTicket || "");
    const nickname = typeof nick === "string" ? nick : nick?.string || "";
    setHit({ v1, v2, nick: nickname, tip: v1 ? "" : "结果缺少用户标识" });
  }

  async function search() {
    if (!keyword.trim() || searching) return;
    setSearching(true);
    try {
      const result = await api<{ data: unknown }>("/admin/api/friends/search", { method: "POST", body: JSON.stringify({ keyword: keyword.trim() }) });
      pickSearch(result.data);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "搜索失败");
    } finally {
      setSearching(false);
    }
  }

  async function send() {
    try {
      await api("/admin/api/friends/add", {
        method: "POST",
        body: JSON.stringify({ v1: hit?.v1, v2: hit?.v2 || "", verify, scene: 3 }),
      });
      toast.success("好友申请已发送");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "发送失败");
    }
  }

  return (
    <div className="bg-card p-4 md:rounded-lg md:border md:border-line md:p-5">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void search();
        }}
      >
        <input value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder="微信号 / 手机号" type="search" enterKeyHint="search" className={inputCls} />
        <button className="shrink-0 rounded-md bg-[#f2f2f2] px-4 text-sm" disabled={searching}>{searching ? "搜索中" : "搜索"}</button>
      </form>
      {hit && (
        <div className="mt-4">
          {hit.tip ? (
            <p className="text-sm text-muted">{hit.tip}</p>
          ) : (
            <>
              <div className="flex items-center gap-3">
                <Avatar label={hit.nick || hit.v1} size={48} />
                <div className="min-w-0">
                  <div className="truncate text-[16px]">{hit.nick || hit.v1}</div>
                  <div className="truncate text-xs text-muted">{hit.v1}</div>
                </div>
              </div>
              <label className="mt-4 block text-xs text-muted">验证信息</label>
              <input value={verify} onChange={(e) => setVerify(e.target.value)} className={`${inputCls} mt-1`} />
              <button className={`${btnPrimary} mt-3 flex w-full items-center justify-center gap-1.5 py-2.5`} disabled={!hit.v1} onClick={send}>
                <UserPlus size={16} />
                发送添加申请
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
