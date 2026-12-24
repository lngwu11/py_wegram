"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { RefreshCw, Users } from "lucide-react";
import { api } from "@/lib/api";
import { useDetailParam } from "@/lib/nav";
import type { GroupRow } from "@/lib/types";
import { Avatar } from "@/components/avatar";
import { ContactsSwitch } from "@/components/contacts-switch";
import { Cell, CellGroup, Empty, PageHeader, Pager, SearchBox, Sheet, btnPlain, btnPrimary, inputCls, pageWidthCls } from "@/components/ui";

type Page<T> = { total: number; page: number; size: number; items: T[] };
type Member = { displayname?: string; nickname?: string; username: string; avatar?: string };

const SIZE = 50;

function groupTitle(item: GroupRow) {
  return item.customName || item.groupName || item.id;
}

export default function GroupsPage() {
  const client = useQueryClient();
  const [id, openDetail, closeDetail] = useDetailParam("id");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [syncing, setSyncing] = useState(false);
  const [chosen, setChosen] = useState<GroupRow | null>(null);

  const requests = useQuery({
    queryKey: ["friend-requests"],
    queryFn: () => api<{ items: unknown[] }>("/admin/api/friends/requests?status=pending"),
  });
  const query = useQuery({
    queryKey: ["groups", q, page],
    queryFn: () => api<Page<GroupRow>>(`/admin/api/groups?q=${encodeURIComponent(q)}&page=${page}&size=${SIZE}`),
  });
  const group = query.data?.items.find((item) => item.id === id) || (chosen?.id === id ? chosen : null);

  async function syncNames() {
    if (syncing) return;
    setSyncing(true);
    const tip = toast.loading("正在同步群名，请稍候…");
    try {
      const result = await api<{ updated?: number; message?: string }>("/admin/api/groups/sync-names", { method: "POST", body: "{}" });
      toast.success(result.updated ? `已同步 ${result.updated} 个群` : result.message || "没有更新", { id: tip });
      client.invalidateQueries({ queryKey: ["groups"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "同步失败", { id: tip });
    } finally {
      setSyncing(false);
    }
  }

  const syncBtn = (
    <button title="同步群名" disabled={syncing} className="grid h-9 w-9 place-items-center text-ink md:h-7 md:w-7 md:text-muted md:hover:text-ink" onClick={syncNames}>
      <RefreshCw size={18} className={syncing ? "animate-spin" : ""} />
    </button>
  );

  return (
    <div className="flex min-h-0 flex-1">
      <aside className={`${id ? "hidden" : "flex"} min-h-0 w-full flex-col bg-paper md:flex md:w-[300px] md:shrink-0 md:border-r md:border-line md:bg-[#f7f7f7]`}>
        <PageHeader className="md:hidden" title="群聊" backHref="/contacts/" actions={syncBtn} />
        <div className="flex shrink-0 items-center gap-1 px-2 py-2 md:h-14 md:px-3">
          <SearchBox
            value={q}
            placeholder="群名、群备注或群 id"
            onChange={(v) => {
              setQ(v);
              setPage(1);
            }}
          />
          <span className="hidden md:block">{syncBtn}</span>
        </div>
        <ContactsSwitch active="groups" badge={requests.data?.items?.length || 0} />
        <div className="min-h-0 flex-1 overflow-auto overscroll-contain">
          <div className="bg-card md:bg-transparent">
            {(query.data?.items || []).map((item) => {
              const label = groupTitle(item);
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setChosen(item);
                    openDetail(item.id);
                  }}
                  className={`flex w-full items-center gap-3 pl-4 text-left md:pl-3 ${item.id === id ? "md:bg-[#c9c9c9]" : "active:bg-pick md:hover:bg-[#e6e6e6]"}`}
                >
                  <Avatar src={item.avatar} label={label} size={40} />
                  <span className="min-w-0 flex-1 border-b border-line py-3 pr-4 md:border-0 md:py-2.5 md:pr-3">
                    <span className="block truncate text-[16px] md:text-[14px]">
                      {label}
                      <span className="ml-1 text-[#9b9b9b]">({item.count})</span>
                    </span>
                    {item.customName && item.groupName && <span className="block truncate text-xs text-[#9b9b9b]">{item.groupName}</span>}
                  </span>
                </button>
              );
            })}
            {!query.data?.items?.length && <Empty>{query.isLoading ? "加载中…" : "没有群聊"}</Empty>}
          </div>
          <Pager page={page} total={query.data?.total || 0} size={SIZE} onChange={setPage} />
        </div>
      </aside>
      <section className={`${id ? "flex" : "hidden"} min-h-0 min-w-0 flex-1 flex-col bg-paper md:flex md:bg-chat`}>
        {id && group ? (
          <GroupDetail key={group.id} group={group} onBack={closeDetail} />
        ) : id ? (
          <>
            <PageHeader title="群聊信息" onBack={closeDetail} backMobileOnly />
            <Empty>{query.isLoading ? "加载中…" : "没有找到该群"}</Empty>
          </>
        ) : (
          <div className="grid flex-1 place-items-center text-[#d6d6d6]">
            <Users size={88} strokeWidth={1} />
          </div>
        )}
      </section>
    </div>
  );
}

type SheetKind = "" | "name" | "announce" | "invite" | "kick";

function GroupDetail({ group, onBack }: { group: GroupRow; onBack: () => void }) {
  const client = useQueryClient();
  const [sheet, setSheet] = useState<SheetKind>("");
  const [text, setText] = useState("");
  const [showAll, setShowAll] = useState(false);
  const members = useQuery({
    queryKey: ["members", group.id],
    queryFn: () => api<{ total: number; items: Member[] }>("/admin/api/groups/members?id=" + encodeURIComponent(group.id)),
  });
  const detail = useQuery({
    queryKey: ["group-detail", group.id],
    queryFn: () => api<{ announcement?: string }>("/admin/api/groups/detail?id=" + encodeURIComponent(group.id)),
  });
  const title = groupTitle(group);
  const list = members.data?.items || [];
  const shown = showAll ? list : list.slice(0, 20);
  const announcement = (detail.data?.announcement || "").trim();

  function open(kind: SheetKind) {
    setText(kind === "name" ? group.groupName || "" : kind === "announce" ? detail.data?.announcement || "" : "");
    setSheet(kind);
  }

  async function submit() {
    const body = { id: group.id };
    try {
      if (sheet === "name") {
        await api("/admin/api/groups/name", { method: "PUT", body: JSON.stringify({ ...body, name: text }) });
        toast.success("群名已更新");
        client.invalidateQueries({ queryKey: ["groups"] });
      } else if (sheet === "announce") {
        await api("/admin/api/groups/announcement", { method: "PUT", body: JSON.stringify({ ...body, content: text }) });
        toast.success("公告已更新");
        client.invalidateQueries({ queryKey: ["group-detail", group.id] });
      } else if (sheet === "invite") {
        await api("/admin/api/groups/invite", { method: "POST", body: JSON.stringify({ ...body, wxids: text }) });
        toast.success("已发送邀请");
        client.invalidateQueries({ queryKey: ["members", group.id] });
      } else if (sheet === "kick") {
        await api("/admin/api/groups/kick", { method: "POST", body: JSON.stringify({ ...body, wxids: text }) });
        toast.success("已移除");
        client.invalidateQueries({ queryKey: ["members", group.id] });
      }
      setSheet("");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "操作失败");
    }
  }

  const sheetTitle: Record<Exclude<SheetKind, "">, string> = {
    name: "修改群名称（全员可见）",
    announce: "群公告",
    invite: "邀请成员（wxid，逗号分隔）",
    kick: "移除成员（wxid，逗号分隔）",
  };

  return (
    <>
      <PageHeader title={`${title}(${members.data?.total ?? group.count})`} onBack={onBack} backMobileOnly className="md:bg-chat" />
      <div className="min-h-0 flex-1 overflow-auto">
        <div className={`${pageWidthCls} md:px-6 md:py-6`}>
          <div className="bg-card px-3 py-4 md:rounded-lg md:border md:border-line md:px-5">
            <div className="grid grid-cols-5 gap-x-2 gap-y-4 md:grid-cols-8">
              {shown.map((m) => {
                const label = m.displayname || m.nickname || m.username;
                return (
                  <div key={m.username} className="flex min-w-0 flex-col items-center gap-1" title={`${label}\n${m.username}`}>
                    <Avatar src={m.avatar} label={label} size={48} />
                    <span className="w-full truncate text-center text-[11px] text-muted">{label}</span>
                  </div>
                );
              })}
            </div>
            {members.isLoading && <p className="py-4 text-center text-sm text-muted">加载成员…</p>}
            {list.length > 20 && (
              <button className="mt-4 w-full text-center text-sm text-muted" onClick={() => setShowAll((v) => !v)}>
                {showAll ? "收起" : `查看全部群成员（${list.length}）`}
              </button>
            )}
          </div>
          <CellGroup>
            <Cell label="群聊名称" value={group.groupName || "未同步"} onClick={() => open("name")} />
            {group.customName && <Cell label="群备注" value={group.customName} chevron={false} />}
            <Cell label="群公告" desc={announcement || "未设置"} onClick={() => open("announce")} />
            <Cell label="群 id" value={<span className="select-all">{group.id}</span>} chevron={false} />
          </CellGroup>
          <CellGroup>
            <Cell label="邀请成员" onClick={() => open("invite")} />
            <Cell label="移除成员" danger onClick={() => open("kick")} />
          </CellGroup>
          <div className="mt-6 px-4 md:px-0">
            <Link
              href={`/messages/?kind=chat&peer=${encodeURIComponent(group.id)}&name=${encodeURIComponent(title)}`}
              className={`${btnPrimary} block py-3 text-center text-[16px]`}
            >
              发消息
            </Link>
          </div>
        </div>
      </div>
      <Sheet open={!!sheet} onClose={() => setSheet("")} title={sheet ? sheetTitle[sheet] : ""}>
        {sheet === "announce" ? (
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={6} className={inputCls} autoFocus />
        ) : (
          <input value={text} onChange={(e) => setText(e.target.value)} className={inputCls} autoFocus />
        )}
        <div className="mt-4 grid grid-cols-2 gap-2">
          <button className={btnPlain} onClick={() => setSheet("")}>取消</button>
          <button className={sheet === "kick" ? "rounded-md bg-clay px-4 py-2 text-sm text-white" : btnPrimary} onClick={submit}>
            {sheet === "kick" ? "移除" : "确定"}
          </button>
        </div>
      </Sheet>
    </>
  );
}
