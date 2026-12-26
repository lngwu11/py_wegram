"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageCircle } from "lucide-react";
import { api, currentAccount, wsUrl } from "@/lib/api";
import { isMobileNow } from "@/lib/nav";
import type { Conversation, MessageItem, StatusPayload } from "@/lib/types";
import { useHideTabs } from "@/components/chrome";
import { PageHeader, SearchBox } from "@/components/ui";
import { ChatPanel } from "@/components/messages/chat-panel";
import { ConversationList } from "@/components/messages/conversation-list";

type Folder = "chat" | "official";
type Nav = { folder: Folder; peer: string; name: string };
type Thread = { items: MessageItem[]; hasMore: boolean };

const LISTS: Folder[] = ["chat", "official"];

function cacheKey(kind: string) {
  return "wegram.conversations." + (currentAccount() || "default") + "." + kind;
}

function readConvCache(kind: string): Conversation[] | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    const raw = sessionStorage.getItem(cacheKey(kind));
    if (!raw) return undefined;
    const data = JSON.parse(raw);
    return Array.isArray(data) ? (data as Conversation[]) : undefined;
  } catch {
    return undefined;
  }
}

function writeConvCache(kind: string, rows: Conversation[] | undefined) {
  if (typeof window === "undefined" || !rows) return;
  try {
    sessionStorage.setItem(cacheKey(kind), JSON.stringify(rows));
  } catch {
    /* quota / private mode */
  }
}

function readNav(): Nav {
  if (typeof window === "undefined") return { folder: "chat", peer: "", name: "" };
  const params = new URLSearchParams(window.location.search);
  const peer = params.get("peer") || "";
  const folder: Folder = params.get("kind") === "official" || peer.startsWith("gh_") ? "official" : "chat";
  return { folder, peer, name: params.get("name") || "" };
}

function resolvePeer(item: MessageItem, selfWxid: string) {
  if ((item.from_wxid || "").endsWith("@chatroom")) return item.from_wxid;
  return item.from_wxid === selfWxid ? item.to_wxid : item.from_wxid;
}

function MessagesInner() {
  const client = useQueryClient();
  const [nav, setNav] = useState<Nav>({ folder: "chat", peer: "", name: "" });
  const [live, setLive] = useState<MessageItem[]>([]);
  const [older, setOlder] = useState<MessageItem[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [q, setQ] = useState("");
  const [unreadTick, setUnreadTick] = useState(0);
  const navRef = useRef(nav);
  navRef.current = nav;
  // 本地未读：仅点进会话才清零，服务端数字只会把它调大
  const unreadMap = useRef<Record<string, number>>({});
  const clearedPeers = useRef<Set<string>>(new Set());
  const refetchTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const { folder, peer } = nav;

  useHideTabs(!!peer || folder === "official");

  const status = useQuery({ queryKey: ["status"], queryFn: () => api<StatusPayload>("/admin/api/status") });
  const unreadTotal = useQuery({ queryKey: ["unread-total"], queryFn: () => api<{ total: number }>("/admin/api/messages/unread") });
  const chats = useQuery({
    queryKey: ["conversations", "chat"],
    queryFn: () => api<Conversation[]>("/admin/api/conversations?kind=chat"),
    staleTime: 15_000,
  });
  const officials = useQuery({
    queryKey: ["conversations", "official"],
    queryFn: () => api<Conversation[]>("/admin/api/conversations?kind=official"),
    staleTime: 15_000,
  });
  const thread = useQuery({
    queryKey: ["messages", peer],
    enabled: !!peer,
    queryFn: () => api<Thread>("/admin/api/messages?peer=" + encodeURIComponent(peer) + "&size=40"),
  });
  const selfWxid = status.data?.wxid || "";
  const selfRef = useRef(selfWxid);
  selfRef.current = selfWxid;

  function unreadOf(id: string) {
    void unreadTick;
    return unreadMap.current[id] || 0;
  }

  function paintUnread() {
    setUnreadTick((n) => n + 1);
  }

  function applyServerUnread(rows: Conversation[]) {
    let changed = false;
    for (const row of rows) {
      const id = row.peer;
      const server = row.unread || 0;
      if (clearedPeers.current.has(id)) {
        if (server === 0) clearedPeers.current.delete(id);
        if (unreadMap.current[id] !== 0) {
          unreadMap.current[id] = 0;
          changed = true;
        }
        continue;
      }
      const local = unreadMap.current[id];
      if (local === undefined || server > local) {
        unreadMap.current[id] = server;
        changed = true;
      }
    }
    if (changed) paintUnread();
  }

  async function markPeerRead(target: string) {
    if (!target) return;
    clearedPeers.current.add(target);
    unreadMap.current[target] = 0;
    paintUnread();
    for (const list of LISTS) {
      client.setQueryData<Conversation[]>(["conversations", list], (old) =>
        old ? old.map((row) => (row.peer === target ? { ...row, unread: 0 } : row)) : old
      );
    }
    try {
      await api("/admin/api/messages/read", { method: "POST", body: JSON.stringify({ peer: target }) });
      client.invalidateQueries({ queryKey: ["unread-total"] });
    } catch {
      clearedPeers.current.delete(target);
    }
  }

  /** push=true 且在移动端时写入一条历史，返回键可退回上一级 */
  function go(next: Nav, push: boolean) {
    const query = new URLSearchParams({ kind: next.folder });
    if (next.peer) query.set("peer", next.peer);
    if (next.peer && next.name) query.set("name", next.name);
    const url = "/messages/?" + query.toString();
    if (push && isMobileNow()) window.history.pushState({ ...window.history.state, wg: "messages" }, "", url);
    else window.history.replaceState(window.history.state, "", url);
    setNav(next);
  }

  function openFolder() {
    setQ("");
    go({ folder: "official", peer: "", name: "" }, true);
  }

  function openConversation(nextPeer: string, title = "") {
    if (!nextPeer) return;
    go({ folder: nav.folder, peer: nextPeer, name: title }, !nav.peer);
    void markPeerRead(nextPeer);
  }

  function back() {
    if ((window.history.state as { wg?: string } | null)?.wg === "messages") {
      window.history.back();
      return;
    }
    if (nav.peer) go({ folder: nav.folder, peer: "", name: "" }, false);
    else go({ folder: "chat", peer: "", name: "" }, false);
  }

  useEffect(() => {
    const cachedChat = readConvCache("chat");
    const cachedOfficial = readConvCache("official");
    if (cachedChat && !client.getQueryData(["conversations", "chat"])) {
      client.setQueryData(["conversations", "chat"], cachedChat);
    }
    if (cachedOfficial && !client.getQueryData(["conversations", "official"])) {
      client.setQueryData(["conversations", "official"], cachedOfficial);
    }
    const first = readNav();
    setNav(first);
    // 深链带 peer 视为已打开会话
    if (first.peer) void markPeerRead(first.peer);
    const onPop = () => setNav(readNav());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (chats.data) {
      applyServerUnread(chats.data);
      writeConvCache("chat", chats.data);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chats.data]);

  useEffect(() => {
    if (officials.data) {
      applyServerUnread(officials.data);
      writeConvCache("official", officials.data);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [officials.data]);

  useEffect(() => {
    setLive([]);
    setOlder([]);
    setHasMore(!!thread.data?.hasMore);
  }, [peer, thread.data]);

  useEffect(() => {
    const socket = new WebSocket(wsUrl());
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      const current = navRef.current.peer;
      if (payload.event === "profile" && payload.peer) {
        const patch = (list: Conversation[] | undefined) =>
          list
            ? list.map((row) =>
                row.peer === payload.peer
                  ? { ...row, title: payload.title || row.title, avatar: payload.avatar || row.avatar }
                  : row
              )
            : list;
        for (const list of LISTS) client.setQueryData<Conversation[]>(["conversations", list], patch);
        return;
      }
      if (payload.event === "names" && payload.msgId) {
        const patchName = (row: MessageItem) =>
          row.msg_id === payload.msgId
            ? {
                ...row,
                contact_name: payload.contactName || row.contact_name,
                sender_name: payload.senderName || row.sender_name,
              }
            : row;
        setLive((prev) => prev.map(patchName));
        setOlder((prev) => prev.map(patchName));
        client.setQueryData<Thread>(["messages", current], (old) =>
          old ? { ...old, items: (old.items || []).map(patchName) } : old
        );
        return;
      }
      if (payload.event === "media" && payload.msgId && payload.mediaUrl) {
        const patch = (row: MessageItem) =>
          row.msg_id === payload.msgId
            ? {
                ...row,
                mediaUrl: payload.mediaUrl,
                rich: row.rich?.kind === "emoji" ? { ...row.rich, url: payload.mediaUrl, mediaUrl: payload.mediaUrl } : row.rich,
              }
            : row;
        setLive((prev) => prev.map(patch));
        setOlder((prev) => prev.map(patch));
        client.setQueryData<Thread>(["messages", current], (old) => (old ? { ...old, items: (old.items || []).map(patch) } : old));
        return;
      }
      if (payload.event !== "message" || !payload.item) return;
      const item = payload.item as MessageItem;
      const self = selfRef.current;
      const resolved = resolvePeer(item, self);
      if (!resolved) return;

      const author = (item.from_wxid || "").endsWith("@chatroom") ? item.sender_wxid : item.from_wxid;
      const isMine = !!self && author === self;

      let known = false;
      const bump = (list: Conversation[] | undefined) => {
        if (!list) return list;
        return list.map((row) => {
          if (row.peer !== resolved) return row;
          known = true;
          return {
            ...row,
            text: item.text || row.text,
            sender_name: item.sender_name || row.sender_name,
            create_time: item.create_time || row.create_time,
            total: (row.total || 0) + 1,
            unread: isMine || resolved === current ? row.unread : (row.unread || 0) + 1,
          };
        });
      };
      for (const list of LISTS) client.setQueryData<Conversation[]>(["conversations", list], bump);
      if (!known) {
        const target: Folder = resolved.startsWith("gh_") ? "official" : "chat";
        client.setQueryData<Conversation[]>(["conversations", target], (old) => {
          const rows = old || [];
          if (rows.some((row) => row.peer === resolved)) return rows;
          return [
            {
              peer: resolved,
              title: item.contact_name || resolved,
              text: item.text || "",
              create_time: item.create_time || 0,
              total: 1,
              unread: isMine || resolved === current ? 0 : 1,
              kind: resolved.endsWith("@chatroom") ? "group" : resolved.startsWith("gh_") ? "official" : "private",
              sender_name: item.sender_name,
              avatar: item.avatar,
            },
            ...rows,
          ];
        });
        if (refetchTimer.current) clearTimeout(refetchTimer.current);
        refetchTimer.current = setTimeout(() => client.invalidateQueries({ queryKey: ["conversations"] }), 800);
      }

      if (resolved === current) {
        setLive((prev) => (prev.some((row) => row.msg_id === item.msg_id) ? prev : [...prev, item]));
        if (!isMine) void markPeerRead(resolved);
        return;
      }
      if (isMine) return;

      clearedPeers.current.delete(resolved);
      unreadMap.current[resolved] = (unreadMap.current[resolved] || 0) + 1;
      paintUnread();
      client.setQueryData<{ total: number }>(["unread-total"], (old) => ({ total: (old?.total || 0) + 1 }));
    };
    return () => socket.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client]);

  const items = useMemo(() => {
    const base = [...older, ...(thread.data?.items || []), ...live];
    const seen = new Set<string>();
    return base.filter((item) => {
      if (seen.has(item.msg_id)) return false;
      seen.add(item.msg_id);
      return true;
    });
  }, [older, thread.data, live]);

  const current = useMemo(
    () => [...(chats.data || []), ...(officials.data || [])].find((row) => row.peer === peer),
    [chats.data, officials.data, peer]
  );

  const visibleRows = useMemo(() => {
    const base = (folder === "chat" ? chats.data : officials.data) || [];
    const word = q.trim().toLowerCase();
    const rows = word ? base.filter((row) => (row.title || row.peer).toLowerCase().includes(word)) : base;
    return rows;
  }, [folder, chats.data, officials.data, q]);

  async function loadOlder() {
    const first = items[0];
    if (!first || !peer) return;
    const page = await api<Thread>(
      `/admin/api/messages?peer=${encodeURIComponent(peer)}&size=40&before=${first.create_time}&before_id=${encodeURIComponent(first.msg_id)}`
    );
    setOlder((prev) => [...page.items, ...prev]);
    setHasMore(page.hasMore);
  }

  async function sendReply(text: string) {
    await api("/admin/api/messages/send", { method: "POST", body: JSON.stringify({ peer, text }) });
    setLive((prev) => [
      ...prev,
      {
        msg_id: `local-${Date.now()}`,
        from_wxid: selfWxid,
        to_wxid: peer,
        sender_wxid: selfWxid,
        sender_name: "我",
        contact_name: "",
        create_time: Math.floor(Date.now() / 1000),
        text,
        avatar: status.data?.avatar || "",
      },
    ]);
  }

  const login = status.data?.login;
  const pluginOnly = status.data?.receiveMessages === false;
  const total = unreadTotal.data?.total || 0;
  const stateText = pluginOnly ? "(仅插件)" : login === "offline" ? "(未连接)" : status.data?.sync?.running ? "(收取中…)" : total > 0 ? `(${total > 99 ? "99+" : total})` : "";
  const loadingList = folder === "chat" ? chats.isLoading && !chats.data : officials.isLoading && !officials.data;
  const title = current?.title || nav.name || peer;

  return (
    <div className="flex min-h-0 flex-1">
      <aside className={`${peer ? "hidden" : "flex"} min-h-0 w-full flex-col bg-paper md:flex md:w-[280px] md:shrink-0 md:border-r md:border-line md:bg-[#f7f7f7]`}>
        {folder === "chat" ? (
          <>
            <PageHeader className="md:hidden" title={`消息${stateText}`} />
            <div className="shrink-0 px-2 py-2 md:flex md:h-14 md:items-center md:px-3">
              <SearchBox value={q} onChange={setQ} />
            </div>
            {pluginOnly && folder === "chat" && (
              <p className="shrink-0 border-b border-line bg-[#fff8ee] px-3 py-2 text-xs leading-5 text-warn">
                当前账号已关闭消息收录。新消息不会入库，猜成语和抢红包仍会处理回调。可在设置里重新开启接收消息。
              </p>
            )}
          </>
        ) : (
          <PageHeader title="订阅号消息" onBack={back} />
        )}
        <div className="min-h-0 flex-1 overflow-auto overscroll-contain">
          <ConversationList
            rows={visibleRows}
            officialRows={officials.data}
            showFolder={folder === "chat" && !q.trim()}
            activePeer={peer}
            unreadOf={unreadOf}
            onOpen={openConversation}
            onOpenFolder={openFolder}
            emptyText={loadingList ? "加载中…" : q.trim() ? "没有匹配的会话" : "还没有会话"}
          />
        </div>
      </aside>
      <section className={`${peer ? "flex" : "hidden"} min-h-0 min-w-0 flex-1 flex-col bg-paper md:flex md:bg-chat`}>
        {peer ? (
          <ChatPanel
            key={peer}
            title={title}
            isGroup={peer.endsWith("@chatroom")}
            readOnly={peer.startsWith("gh_")}
            items={items}
            hasMore={hasMore}
            selfWxid={selfWxid}
            selfAvatar={status.data?.avatar || ""}
            backBadge={total}
            onBack={back}
            onLoadOlder={loadOlder}
            onSend={sendReply}
          />
        ) : (
          <div className="grid flex-1 place-items-center text-[#d6d6d6]">
            <MessageCircle size={88} strokeWidth={1} />
          </div>
        )}
      </section>
    </div>
  );
}

export default function MessagesPage() {
  return <MessagesInner />;
}
