"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { useVirtualizer } from "@tanstack/react-virtual";
import { api, wsUrl } from "@/lib/api";
import type { Conversation, MessageItem, StatusPayload } from "@/lib/types";
import { Suspense } from "react";

function timeText(ts?: number) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString();
}

function MessagesInner() {
  const params = useSearchParams();
  const kind = params.get("kind") === "private" ? "private" : "group";
  const peer = params.get("peer") || "";
  const client = useQueryClient();
  const [live, setLive] = useState<MessageItem[]>([]);
  const [older, setOlder] = useState<MessageItem[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const parentRef = useRef<HTMLDivElement>(null);

  const status = useQuery({ queryKey: ["status"], queryFn: () => api<StatusPayload>("/admin/api/status") });
  const peers = useQuery({
    queryKey: ["conversations", kind],
    queryFn: () => api<Conversation[]>("/admin/api/conversations?kind=" + kind),
  });
  const thread = useQuery({
    queryKey: ["messages", peer],
    enabled: !!peer,
    queryFn: () => api<{ items: MessageItem[]; hasMore: boolean }>("/admin/api/messages?peer=" + encodeURIComponent(peer) + "&size=40"),
  });

  useEffect(() => {
    setLive([]);
    setOlder([]);
    setHasMore(!!thread.data?.hasMore);
  }, [peer, thread.data]);

  useEffect(() => {
    const socket = new WebSocket(wsUrl());
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      if (payload.event !== "message" || !payload.item || !peer) return;
      const item = payload.item as MessageItem;
      const selfWxid = status.data?.wxid || "";
      const resolved = (item.from_wxid || "").endsWith("@chatroom")
        ? item.from_wxid
        : item.from_wxid === selfWxid ? item.to_wxid : item.from_wxid;
      if (resolved !== peer) return;
      setLive((prev) => prev.some((row) => row.msg_id === item.msg_id) ? prev : [...prev, item]);
    };
    return () => socket.close();
  }, [peer, status.data?.wxid]);

  const items = useMemo(() => {
    const base = [...older, ...(thread.data?.items || []), ...live];
    const seen = new Set<string>();
    return base.filter((item) => {
      if (seen.has(item.msg_id)) return false;
      seen.add(item.msg_id);
      return true;
    });
  }, [older, thread.data, live]);

  const virtual = useVirtualizer({
    count: items.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 92,
    overscan: 8,
  });

  async function loadOlder() {
    const first = items[0];
    if (!first || !peer) return;
    const page = await api<{ items: MessageItem[]; hasMore: boolean }>(
      `/admin/api/messages?peer=${encodeURIComponent(peer)}&size=40&before=${first.create_time}&before_id=${encodeURIComponent(first.msg_id)}`
    );
    setOlder((prev) => [...page.items, ...prev]);
    setHasMore(page.hasMore);
  }

  function go(nextKind: string, nextPeer = "") {
    const query = new URLSearchParams({ kind: nextKind });
    if (nextPeer) query.set("peer", nextPeer);
    location.assign("/messages/?" + query.toString());
    client.invalidateQueries({ queryKey: ["conversations"] });
  }

  return (
    <div>
      <h1 className="font-[family-name:var(--font-source)] text-3xl">消息</h1>
      <div className="mt-4 inline-flex rounded-lg border border-line bg-card p-1 text-sm">
        <button className={`rounded-md px-3 py-1.5 ${kind === "group" ? "bg-pine text-white" : ""}`} onClick={() => go("group")}>群消息</button>
        <button className={`rounded-md px-3 py-1.5 ${kind === "private" ? "bg-pine text-white" : ""}`} onClick={() => go("private")}>私聊</button>
      </div>
      <div className="mt-4 grid min-h-[70vh] gap-4 lg:grid-cols-[280px_1fr]">
        <aside className="max-h-[70vh] overflow-auto rounded-2xl border border-line bg-card">
          {(peers.data || []).map((item) => (
            <button key={item.peer} onClick={() => go(kind, item.peer)} className={`block w-full border-b border-line px-4 py-3 text-left ${item.peer === peer ? "bg-moss" : ""}`}>
              <strong className="block text-sm">{item.title}</strong>
              {kind === "group" && item.customName && <span className="text-xs text-muted">备注 {item.customName}</span>}
              <span className="mt-1 block truncate text-xs text-muted">{item.text}</span>
              <span className="text-[11px] text-muted">{timeText(item.create_time)} · {item.total} 条</span>
            </button>
          ))}
          {!peers.data?.length && <p className="p-4 text-sm text-muted">还没有会话</p>}
        </aside>
        <section className="flex min-h-[70vh] flex-col rounded-2xl border border-line bg-card">
          {!peer && <p className="p-6 text-sm text-muted">选择一个会话</p>}
          {peer && (
            <>
              <div className="flex items-center justify-between border-b border-line px-4 py-3 text-sm">
                <strong>{peers.data?.find((item) => item.peer === peer)?.title || peer}</strong>
                {hasMore && <button className="text-pine" onClick={loadOlder}>加载更早</button>}
              </div>
              <div ref={parentRef} className="min-h-0 flex-1 overflow-auto">
                <div style={{ height: virtual.getTotalSize(), position: "relative" }}>
                  {virtual.getVirtualItems().map((row) => {
                    const item = items[row.index];
                    return (
                      <article
                        key={item.msg_id}
                        ref={virtual.measureElement}
                        data-index={row.index}
                        className="absolute left-0 top-0 w-full px-4 py-2"
                        style={{ transform: `translateY(${row.start}px)` }}
                      >
                        <div className="text-xs text-muted">{item.sender_name || item.sender_wxid} · {timeText(item.create_time)}</div>
                        {item.text && <p className="mt-1 whitespace-pre-wrap text-sm">{item.text}</p>}
                        {item.mediaUrl && (/\.(png|jpg|jpeg|gif|webp)$/i.test(item.mediaUrl)
                          ? <a href={item.mediaUrl} target="_blank" rel="noreferrer"><img alt="" src={item.mediaUrl} className="mt-2 max-h-48 rounded-lg" /></a>
                          : <a className="text-sm text-pine" href={item.mediaUrl} target="_blank" rel="noreferrer">打开文件</a>)}
                      </article>
                    );
                  })}
                </div>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}

export default function MessagesPage() {
  return (
    <Suspense fallback={<p className="text-sm text-muted">加载消息…</p>}>
      <MessagesInner />
    </Suspense>
  );
}
