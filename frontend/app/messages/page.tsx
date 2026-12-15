"use client";

import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import { toast } from "sonner";
import { Avatar } from "@/components/avatar";
import { MessageBody } from "@/components/message-body";
import { api, wsUrl } from "@/lib/api";
import type { Conversation, MessageItem, StatusPayload } from "@/lib/types";

function timeText(ts?: number) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString();
}

type ChatKind = "group" | "private" | "official";

function readSelection() {
  if (typeof window === "undefined") return { kind: "group" as ChatKind, peer: "" };
  const params = new URLSearchParams(window.location.search);
  const raw = params.get("kind");
  const kind: ChatKind = raw === "private" || raw === "official" ? raw : "group";
  return { kind, peer: params.get("peer") || "" };
}

function resolvePeer(item: MessageItem, selfWxid: string) {
  if ((item.from_wxid || "").endsWith("@chatroom")) return item.from_wxid;
  return item.from_wxid === selfWxid ? item.to_wxid : item.from_wxid;
}

function UnreadDot({ count }: { count: number }) {
  if (count <= 0) return null;
  const text = count > 99 ? "99+" : String(count);
  return (
    <span className="ml-auto inline-grid min-w-[18px] shrink-0 place-items-center rounded-full bg-clay px-1.5 py-0.5 text-[10px] leading-none text-white">
      {text}
    </span>
  );
}

function MessagesInner() {
  const client = useQueryClient();
  const [kind, setKind] = useState<ChatKind>("group");
  const [peer, setPeer] = useState("");
  const [live, setLive] = useState<MessageItem[]>([]);
  const [older, setOlder] = useState<MessageItem[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [unreadTick, setUnreadTick] = useState(0);
  const parentRef = useRef<HTMLDivElement>(null);
  const stickBottom = useRef(true);
  const peerRef = useRef(peer);
  peerRef.current = peer;
  // 跨 tab 保留未读；仅点进会话才清零
  const unreadMap = useRef<Record<string, number>>({});
  const clearedPeers = useRef<Set<string>>(new Set());
  const booted = useRef(false);

  const status = useQuery({ queryKey: ["status"], queryFn: () => api<StatusPayload>("/admin/api/status") });
  const peers = useQuery({
    queryKey: ["conversations", kind],
    queryFn: () => api<Conversation[]>("/admin/api/conversations?kind=" + kind),
    staleTime: 15_000,
  });
  const thread = useQuery({
    queryKey: ["messages", peer],
    enabled: !!peer,
    queryFn: () => api<{ items: MessageItem[]; hasMore: boolean }>("/admin/api/messages?peer=" + encodeURIComponent(peer) + "&size=40"),
  });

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
      if (local === undefined) {
        unreadMap.current[id] = server;
        changed = true;
      } else if (server > local) {
        unreadMap.current[id] = server;
        changed = true;
      }
    }
    if (changed) paintUnread();
  }

  async function markPeerRead(target: string, listKind: ChatKind) {
    if (!target) return;
    clearedPeers.current.add(target);
    unreadMap.current[target] = 0;
    paintUnread();
    client.setQueryData<Conversation[]>(["conversations", listKind], (old) =>
      (old || []).map((row) => (row.peer === target ? { ...row, unread: 0 } : row))
    );
    try {
      await api("/admin/api/messages/read", { method: "POST", body: JSON.stringify({ peer: target }) });
      client.invalidateQueries({ queryKey: ["unread-total"] });
    } catch {
      clearedPeers.current.delete(target);
    }
  }

  function writeUrl(nextKind: ChatKind, nextPeer: string) {
    const query = new URLSearchParams({ kind: nextKind });
    if (nextPeer) query.set("peer", nextPeer);
    window.history.replaceState(null, "", "/messages/?" + query.toString());
  }

  /** 仅切换 tab：不清未读、不标已读 */
  function switchKind(nextKind: ChatKind) {
    if (nextKind === kind && !peer) return;
    writeUrl(nextKind, "");
    setKind(nextKind);
    setPeer("");
    setDraft("");
  }

  /** 点进会话才标已读 */
  function openConversation(nextPeer: string) {
    if (!nextPeer) return;
    writeUrl(kind, nextPeer);
    setPeer(nextPeer);
    setDraft("");
    void markPeerRead(nextPeer, kind);
  }

  useEffect(() => {
    if (booted.current) return;
    booted.current = true;
    const next = readSelection();
    setKind(next.kind);
    setPeer(next.peer);
    // 深链带 peer 视为已打开会话
    if (next.peer) void markPeerRead(next.peer, next.kind);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (peers.data) applyServerUnread(peers.data);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [peers.data]);

  useEffect(() => {
    setLive([]);
    setOlder([]);
    setHasMore(!!thread.data?.hasMore);
    stickBottom.current = true;
  }, [peer, thread.data]);

  useEffect(() => {
    const socket = new WebSocket(wsUrl());
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      if (payload.event === "media" && payload.msgId && payload.mediaUrl) {
        const patch = (row: MessageItem) =>
          row.msg_id === payload.msgId
            ? {
                ...row,
                mediaUrl: payload.mediaUrl,
                rich:
                  row.rich?.kind === "emoji"
                    ? { ...row.rich, url: payload.mediaUrl, mediaUrl: payload.mediaUrl }
                    : row.rich,
              }
            : row;
        setLive((prev) => prev.map(patch));
        setOlder((prev) => prev.map(patch));
        client.setQueryData<{ items: MessageItem[]; hasMore: boolean }>(["messages", peerRef.current], (old) =>
          old ? { ...old, items: (old.items || []).map(patch) } : old
        );
        return;
      }
      if (payload.event !== "message" || !payload.item) return;
      const item = payload.item as MessageItem;
      const selfWxid = status.data?.wxid || "";
      const resolved = resolvePeer(item, selfWxid);
      if (!resolved) return;

      const author = (item.from_wxid || "").endsWith("@chatroom")
        ? item.sender_wxid
        : item.from_wxid;
      const isMine = !!selfWxid && author === selfWxid;

      if (resolved === peerRef.current) {
        setLive((prev) => (prev.some((row) => row.msg_id === item.msg_id) ? prev : [...prev, item]));
        if (!isMine) void markPeerRead(resolved, kind);
        return;
      }

      if (isMine) return;

      clearedPeers.current.delete(resolved);
      unreadMap.current[resolved] = (unreadMap.current[resolved] || 0) + 1;
      paintUnread();

      const bump = (list: Conversation[] | undefined) => {
        if (!list) return list;
        return list.map((row) => {
          if (row.peer !== resolved) return row;
          return {
            ...row,
            text: item.text || row.text,
            create_time: item.create_time || row.create_time,
            total: (row.total || 0) + 1,
            unread: (row.unread || 0) + 1,
          };
        });
      };
      client.setQueryData<Conversation[]>(["conversations", "group"], bump);
      client.setQueryData<Conversation[]>(["conversations", "private"], bump);
      client.setQueryData<Conversation[]>(["conversations", "official"], bump);
      client.setQueryData<{ total: number }>(["unread-total"], (old) => ({
        total: (old?.total || 0) + 1,
      }));
    };
    return () => socket.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status.data?.wxid, client, kind]);

  const items = useMemo(() => {
    const base = [...older, ...(thread.data?.items || []), ...live];
    const seen = new Set<string>();
    return base.filter((item) => {
      if (seen.has(item.msg_id)) return false;
      seen.add(item.msg_id);
      return true;
    });
  }, [older, thread.data, live]);

  const current = peers.data?.find((item) => item.peer === peer);

  const virtual = useVirtualizer({
    count: items.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 96,
    overscan: 8,
  });

  useEffect(() => {
    if (!items.length || !stickBottom.current) return;
    requestAnimationFrame(() => {
      virtual.scrollToIndex(items.length - 1, { align: "end" });
    });
  }, [items.length, virtual]);

  async function loadOlder() {
    const first = items[0];
    if (!first || !peer) return;
    stickBottom.current = false;
    const page = await api<{ items: MessageItem[]; hasMore: boolean }>(
      `/admin/api/messages?peer=${encodeURIComponent(peer)}&size=40&before=${first.create_time}&before_id=${encodeURIComponent(first.msg_id)}`
    );
    setOlder((prev) => [...page.items, ...prev]);
    setHasMore(page.hasMore);
  }

  async function sendReply(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (!peer || !text || sending) return;
    setSending(true);
    stickBottom.current = true;
    try {
      await api("/admin/api/messages/send", { method: "POST", body: JSON.stringify({ peer, text }) });
      setLive((prev) => [...prev, {
        msg_id: `local-${Date.now()}`,
        from_wxid: status.data?.wxid || "",
        to_wxid: peer,
        sender_wxid: status.data?.wxid || "",
        sender_name: "我",
        contact_name: "",
        create_time: Math.floor(Date.now() / 1000),
        text,
        avatar: status.data?.avatar || "",
      }]);
      setDraft("");
      toast.success("已发送");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "发送失败");
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="mb-2 shrink-0">
        <div className="inline-flex rounded-lg border border-line bg-card p-0.5 text-sm">
          <button className={`rounded-md px-3 py-1 ${kind === "group" ? "bg-pine text-white" : ""}`} onClick={() => switchKind("group")}>群消息</button>
          <button className={`rounded-md px-3 py-1 ${kind === "private" ? "bg-pine text-white" : ""}`} onClick={() => switchKind("private")}>私聊</button>
          <button className={`rounded-md px-3 py-1 ${kind === "official" ? "bg-pine text-white" : ""}`} onClick={() => switchKind("official")}>公众号</button>
        </div>
      </div>
      <div className="grid min-h-0 flex-1 gap-3 lg:grid-cols-[280px_1fr]">
        <aside className="min-h-0 overflow-auto rounded-xl border border-line bg-card">
          {(peers.data || []).map((item) => {
            const unread = unreadOf(item.peer);
            return (
              <button
                key={item.peer}
                onClick={() => openConversation(item.peer)}
                className={`flex w-full items-start gap-3 border-b border-line px-3 py-2.5 text-left ${item.peer === peer ? "bg-moss" : ""}`}
              >
                <span className="mt-0.5 shrink-0">
                  <Avatar src={item.avatar} label={item.title || item.peer} size={40} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2">
                    <strong className="min-w-0 truncate text-sm">{item.title}</strong>
                    <UnreadDot count={unread} />
                  </span>
                  {kind === "group" && item.customName && item.groupName && item.customName !== item.groupName && (
                    <span className="block truncate text-xs text-muted">{item.groupName}</span>
                  )}
                  <span className="mt-0.5 block truncate text-xs text-muted">{item.text}</span>
                  <span className="text-[11px] text-muted">{timeText(item.create_time)}</span>
                </span>
              </button>
            );
          })}
          {!peers.data?.length && <p className="p-4 text-sm text-muted">还没有会话</p>}
        </aside>
        <section className="flex min-h-0 flex-col rounded-xl border border-line bg-card">
          {!peer && <p className="p-6 text-sm text-muted">选择一个会话</p>}
          {peer && (
            <>
              <div className="flex shrink-0 items-center gap-3 border-b border-line px-3 py-2.5 text-sm">
                <Avatar src={current?.avatar} label={current?.title || peer} size={32} />
                <strong className="min-w-0 flex-1 truncate">{current?.title || peer}</strong>
                {hasMore && <button className="text-pine" onClick={loadOlder}>加载更早</button>}
              </div>
              <div
                ref={parentRef}
                className="min-h-0 flex-1 overflow-auto"
                onScroll={() => {
                  const el = parentRef.current;
                  if (!el) return;
                  stickBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
                }}
              >
                <div style={{ height: virtual.getTotalSize(), position: "relative" }}>
                  {virtual.getVirtualItems().map((row) => {
                    const item = items[row.index];
                    const mine = !!status.data?.wxid && item.sender_wxid === status.data.wxid;
                    const avatarSrc = (mine && status.data?.avatar) ? (item.avatar || status.data.avatar) : item.avatar;
                    return (
                      <article
                        key={item.msg_id}
                        ref={virtual.measureElement}
                        data-index={row.index}
                        className="absolute left-0 top-0 w-full px-3 py-2"
                        style={{ transform: `translateY(${row.start}px)` }}
                      >
                        <div className={`flex gap-2 ${mine ? "flex-row-reverse" : ""}`}>
                          <Avatar
                            src={avatarSrc}
                            label={mine ? "我" : (item.sender_name || item.sender_wxid || "?")}
                            size={34}
                            className="mt-0.5"
                          />
                          <div className={`min-w-0 max-w-[78%] ${mine ? "text-right" : ""}`}>
                            <div className="text-xs text-muted">
                              {item.sender_name || item.sender_wxid} · {timeText(item.create_time)}
                            </div>
                            <div className="mt-1">
                              <MessageBody item={item} mine={mine} />
                            </div>
                          </div>
                        </div>
                      </article>
                    );
                  })}
                </div>
              </div>
              {kind !== "official" && (
                <form onSubmit={sendReply} className="flex shrink-0 gap-2 border-t border-line p-3">
                  <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="回复文本消息" className="flex-1 rounded-lg border border-line px-3 py-2 text-sm" />
                  <button disabled={sending || !draft.trim()} className="rounded-lg bg-pine px-4 py-2 text-sm text-white">{sending ? "发送中" : "发送"}</button>
                </form>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}

export default function MessagesPage() {
  return <MessagesInner />;
}
