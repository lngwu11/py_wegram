"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { BookUser, RefreshCw, UserPlus, Users } from "lucide-react";
import { api } from "@/lib/api";
import { useDetailParam } from "@/lib/nav";
import type { Contact } from "@/lib/types";
import { Avatar } from "@/components/avatar";
import { useHideTabs } from "@/components/chrome";
import { ContactsSwitch } from "@/components/contacts-switch";
import {
  Badge,
  Cell,
  CellGroup,
  Check,
  Empty,
  IconTile,
  PageHeader,
  Pager,
  SearchBox,
  Sheet,
  Switch,
  btnPlain,
  btnPrimary,
  inputCls,
  pageWidthCls,
} from "@/components/ui";

type Page = { total: number; items: Contact[] };
type Label = { id: string; name: string };

const SIZE = 50;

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
  // 与昵称相同则不算自定义备注
  if (alias === nickName(item)) return "";
  return alias;
}

function displayName(item: Contact) {
  return remarkName(item) || nickName(item);
}

const chip = "h-7 shrink-0 rounded-full border border-line bg-white px-2.5 text-xs outline-none";

export default function ContactsPage() {
  const client = useQueryClient();
  const [wxid, openDetail, closeDetail] = useDetailParam("wxid");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [kind, setKind] = useState<"all" | "person" | "group">("all");
  const [recv, setRecv] = useState<"all" | "yes" | "no">("all");
  const [label, setLabel] = useState("");
  const [selecting, setSelecting] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [labelSheet, setLabelSheet] = useState(false);
  const [newLabel, setNewLabel] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [chosen, setChosen] = useState<Contact | null>(null);

  useHideTabs(!!wxid);

  const labels = useQuery({
    queryKey: ["labels"],
    queryFn: () => api<{ items: Label[] }>("/admin/api/labels"),
    retry: 0,
  });
  const requests = useQuery({
    queryKey: ["friend-requests"],
    queryFn: () => api<{ items: unknown[] }>("/admin/api/friends/requests?status=pending"),
  });
  const query = useQuery({
    queryKey: ["contacts", q, page, label],
    queryFn: () => api<Page>(`/admin/api/contacts?q=${encodeURIComponent(q)}&page=${page}&size=${SIZE}&label=${encodeURIComponent(label)}`),
  });
  const labelList = labels.data?.items || [];
  const items = (query.data?.items || []).filter((item) => {
    if (kind === "person" && item.isGroup) return false;
    if (kind === "group" && !item.isGroup) return false;
    if (recv === "yes" && !item.isReceive) return false;
    if (recv === "no" && item.isReceive) return false;
    return true;
  });
  const contact = query.data?.items.find((item) => item.wxId === wxid) || (chosen?.wxId === wxid ? chosen : null);

  useEffect(() => {
    if (!selecting) setPicked([]);
  }, [selecting]);

  async function setReceive(wxids: string[], isReceive: boolean) {
    try {
      await Promise.all(
        wxids.map((id) =>
          api("/admin/api/contacts/" + encodeURIComponent(id), { method: "PUT", body: JSON.stringify({ isReceive }) })
        )
      );
      toast.success(isReceive ? "已设为接收" : "已取消接收");
      if (chosen && wxids.includes(chosen.wxId)) setChosen({ ...chosen, isReceive });
      setSelecting(false);
      client.invalidateQueries({ queryKey: ["contacts"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "更新失败");
    }
  }

  async function addToLabel(item: Label) {
    try {
      await api("/admin/api/labels/members", { method: "PUT", body: JSON.stringify({ labelId: item.id, wxids: picked }) });
      toast.success(`已加入标签「${item.name}」`);
      setLabelSheet(false);
      setSelecting(false);
      client.invalidateQueries({ queryKey: ["contacts"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "更新失败");
    }
  }

  async function createLabel() {
    const name = newLabel.trim();
    if (!name) return;
    try {
      await api("/admin/api/labels", { method: "POST", body: JSON.stringify({ name }) });
      toast.success("标签已创建");
      setNewLabel("");
      client.invalidateQueries({ queryKey: ["labels"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "创建失败");
    }
  }

  async function syncContacts() {
    if (syncing) return;
    setSyncing(true);
    const tip = toast.loading("正在同步通讯录，请稍候…");
    try {
      const result = await api<{ total?: number; message?: string }>("/admin/api/contacts/sync", { method: "POST", body: "{}" });
      toast.success(result.total ? `同步 ${result.total} 人` : result.message || "没有更新", { id: tip });
      client.invalidateQueries({ queryKey: ["contacts"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "同步失败", { id: tip });
    } finally {
      setSyncing(false);
    }
  }

  const tools = (
    <>
      <button className="shrink-0 whitespace-nowrap px-2 py-1 text-[15px] text-ink md:px-1.5 md:text-xs md:text-muted md:hover:text-ink" onClick={() => setSelecting((v) => !v)}>
        {selecting ? "完成" : "多选"}
      </button>
      <button title="同步通讯录" disabled={syncing} className="grid h-9 w-9 place-items-center text-ink md:h-7 md:w-7 md:text-muted md:hover:text-ink" onClick={syncContacts}>
        <RefreshCw size={18} className={syncing ? "animate-spin" : ""} />
      </button>
    </>
  );

  return (
    <div className="flex min-h-0 flex-1">
      <aside className={`${wxid ? "hidden" : "flex"} min-h-0 w-full flex-col bg-paper md:flex md:w-[300px] md:shrink-0 md:border-r md:border-line md:bg-[#f7f7f7]`}>
        <PageHeader className="md:hidden" title="通讯录" actions={tools} />
        <div className="flex shrink-0 items-center gap-1 px-2 py-2 md:h-14 md:px-3">
          <SearchBox
            value={q}
            onChange={(v) => {
              setQ(v);
              setPage(1);
            }}
          />
          <span className="hidden shrink-0 items-center md:flex">{tools}</span>
        </div>
        <ContactsSwitch active="contacts" badge={requests.data?.items?.length || 0} />
        <div className="min-h-0 flex-1 overflow-auto overscroll-contain">
          <div className="divide-y divide-line bg-card md:hidden">
            <Cell
              href="/friends/"
              icon={<IconTile bg="#fa9d3b"><UserPlus size={18} /></IconTile>}
              label="新的朋友"
              value={<Badge count={requests.data?.items?.length || 0} />}
            />
            <Cell href="/groups/" icon={<IconTile bg="#07c160"><Users size={18} /></IconTile>} label="群聊" />
          </div>
          <div className="no-scrollbar flex gap-2 overflow-x-auto px-3 py-2">
            <select value={kind} onChange={(e) => setKind(e.target.value as typeof kind)} className={chip}>
              <option value="all">全部类型</option>
              <option value="person">个人</option>
              <option value="group">群</option>
            </select>
            <select value={recv} onChange={(e) => setRecv(e.target.value as typeof recv)} className={chip}>
              <option value="all">接收不限</option>
              <option value="yes">接收</option>
              <option value="no">不接收</option>
            </select>
            <select
              value={label}
              onChange={(e) => {
                setLabel(e.target.value);
                setPage(1);
              }}
              className={chip}
            >
              <option value="">全部标签</option>
              {labelList.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </div>
          <div className="bg-card md:bg-transparent">
            {items.map((item) => {
              const name = displayName(item);
              const remark = remarkName(item);
              const on = picked.includes(item.wxId);
              const active = item.wxId === wxid;
              return (
                <button
                  key={item.wxId}
                  type="button"
                  onClick={() => {
                    if (selecting) {
                      setPicked((prev) => (on ? prev.filter((id) => id !== item.wxId) : [...prev, item.wxId]));
                      return;
                    }
                    setChosen(item);
                    openDetail(item.wxId);
                  }}
                  className={`flex w-full items-center gap-3 pl-4 text-left md:pl-3 ${active && !selecting ? "md:bg-[#c9c9c9]" : "active:bg-pick md:hover:bg-[#e6e6e6]"}`}
                >
                  {selecting && <Check on={on} />}
                  <Avatar src={item.avatar} label={name} size={40} />
                  <span className="flex min-w-0 flex-1 items-center gap-2 border-b border-line py-3 pr-4 md:border-0 md:py-2.5 md:pr-3">
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[16px] md:text-[14px]">{name}</span>
                      {remark && <span className="block truncate text-xs text-[#9b9b9b]">昵称：{nickName(item)}</span>}
                    </span>
                    {item.isGroup && <span className="shrink-0 rounded bg-[#f2f2f2] px-1.5 text-[11px] text-muted">群</span>}
                    {item.isReceive && <span className="shrink-0 rounded bg-moss px-1.5 text-[11px] text-pine">接收</span>}
                  </span>
                </button>
              );
            })}
            {!items.length && <Empty>{query.isLoading ? "加载中…" : "没有联系人"}</Empty>}
          </div>
          <Pager page={page} total={query.data?.total || 0} size={SIZE} onChange={setPage} />
        </div>
        {selecting && (
          <div className="pb-safe shrink-0 border-t border-line bg-bar">
            <div className="flex items-center gap-2 px-3 py-2 text-sm">
              <span className="text-muted">已选 {picked.length}</span>
              <span className="ml-auto" />
              <button disabled={!picked.length} className="rounded-md bg-pine px-2.5 py-1.5 text-white" onClick={() => setReceive(picked, true)}>接收</button>
              <button disabled={!picked.length} className="rounded-md bg-white px-2.5 py-1.5" onClick={() => setReceive(picked, false)}>不接收</button>
              <button disabled={!picked.length} className="rounded-md bg-white px-2.5 py-1.5" onClick={() => setLabelSheet(true)}>标签</button>
            </div>
          </div>
        )}
      </aside>
      <section className={`${wxid ? "flex" : "hidden"} min-h-0 min-w-0 flex-1 flex-col bg-paper md:flex md:bg-chat`}>
        {wxid && contact ? (
          <ContactDetail
            key={contact.wxId}
            item={contact}
            labels={labelList}
            onBack={closeDetail}
            onReceive={(next) => setReceive([contact.wxId], next)}
            onRemarked={(alias) => {
              setChosen({ ...contact, alias });
              client.invalidateQueries({ queryKey: ["contacts"] });
            }}
          />
        ) : wxid ? (
          <>
            <PageHeader title="详细资料" onBack={closeDetail} backMobileOnly />
            <Empty>{query.isLoading ? "加载中…" : "没有找到该联系人"}</Empty>
          </>
        ) : (
          <div className="grid flex-1 place-items-center text-[#d6d6d6]">
            <BookUser size={88} strokeWidth={1} />
          </div>
        )}
      </section>
      <Sheet open={labelSheet} onClose={() => setLabelSheet(false)} title={`加入标签（已选 ${picked.length}）`}>
        <div className="flex flex-wrap gap-2">
          {labelList.map((item) => (
            <button key={item.id} className="rounded-full border border-line px-3 py-1.5 text-sm active:bg-pick" onClick={() => addToLabel(item)}>
              {item.name}
            </button>
          ))}
          {!labelList.length && <p className="text-sm text-muted">{labels.isError ? "标签获取失败" : "还没有标签"}</p>}
        </div>
        <div className="mt-4 flex gap-2">
          <input value={newLabel} onChange={(e) => setNewLabel(e.target.value)} placeholder="新标签名" className={inputCls} />
          <button className={`${btnPlain} shrink-0`} onClick={createLabel}>新建</button>
        </div>
      </Sheet>
    </div>
  );
}

function ContactDetail({
  item,
  labels,
  onBack,
  onReceive,
  onRemarked,
}: {
  item: Contact;
  labels: Label[];
  onBack: () => void;
  onReceive: (next: boolean) => void;
  onRemarked: (alias: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [remarkText, setRemarkText] = useState(item.alias || "");
  const name = displayName(item);
  const remark = remarkName(item);
  const labelNames = (item.labelIds || "")
    .split(",")
    .map((id) => id.trim())
    .filter(Boolean)
    .map((id) => labels.find((l) => l.id === id)?.name || id)
    .join("，");
  const chatHref = `/messages/?kind=chat&peer=${encodeURIComponent(item.wxId)}&name=${encodeURIComponent(name)}`;

  async function saveRemark() {
    try {
      await api("/admin/api/friends/remark", { method: "POST", body: JSON.stringify({ wxid: item.wxId, remark: remarkText }) });
      toast.success("备注已更新");
      setEditing(false);
      onRemarked(remarkText);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "更新失败");
    }
  }

  return (
    <>
      <PageHeader title="" onBack={onBack} backMobileOnly className="border-b-0 bg-card md:bg-chat" />
      <div className="min-h-0 flex-1 overflow-auto">
        <div className={`${pageWidthCls} md:px-6 md:py-8`}>
          <div className="flex items-start gap-4 bg-card px-6 pb-7 pt-3 md:rounded-lg md:border md:border-line md:pt-6">
            <Avatar src={item.avatar} label={name} size={64} />
            <div className="min-w-0 flex-1 pt-0.5">
              <h2 className="truncate text-[20px] font-medium">{name}</h2>
              {remark && <p className="mt-1 truncate text-sm text-muted">昵称：{nickName(item)}</p>}
              <p className="mt-1 select-all break-all text-sm text-muted">微信号：{item.wxId}</p>
            </div>
          </div>
          <CellGroup>
            {!item.isGroup && <Cell label="备注" value={remark || "未设置"} onClick={() => setEditing(true)} />}
            <Cell label="标签" value={labelNames || "无"} chevron={false} />
            <Cell label="类型" value={item.isGroup ? "群聊" : "个人"} chevron={false} />
          </CellGroup>
          <CellGroup>
            <Cell label="接收消息" desc="开启后该联系人的消息会入库并推送；关闭后仍会处理插件" value={<Switch checked={!!item.isReceive} onChange={onReceive} />} chevron={false} />
          </CellGroup>
          <div className="mt-6 px-4 md:px-0">
            <Link href={chatHref} className={`${btnPrimary} block py-3 text-center text-[16px]`}>
              发消息
            </Link>
          </div>
        </div>
      </div>
      <Sheet open={editing} onClose={() => setEditing(false)} title="设置备注">
        <input value={remarkText} onChange={(e) => setRemarkText(e.target.value)} className={inputCls} autoFocus />
        <div className="mt-4 grid grid-cols-2 gap-2">
          <button className={btnPlain} onClick={() => setEditing(false)}>取消</button>
          <button className={btnPrimary} onClick={saveRemark}>保存</button>
        </div>
      </Sheet>
    </>
  );
}
