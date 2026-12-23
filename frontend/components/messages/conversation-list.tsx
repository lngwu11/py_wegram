"use client";

import { Newspaper } from "lucide-react";
import { Avatar } from "@/components/avatar";
import { Badge, Empty } from "@/components/ui";
import { WxText } from "@/components/wx-text";
import { listTime, useIsMobile } from "@/lib/nav";
import type { Conversation } from "@/lib/types";

export const OFFICIAL_FOLDER = "__official__";

type RowProps = {
  title: string;
  preview: string;
  time?: number;
  avatar: React.ReactNode;
  unread: number;
  dot?: boolean;
  active?: boolean;
  onClick: () => void;
};

function Row({ title, preview, time, avatar, unread, dot, active, onClick }: RowProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex w-full items-stretch gap-3 pl-4 text-left md:pl-3 ${active ? "md:bg-[#c9c9c9]" : "active:bg-pick md:hover:bg-[#e6e6e6]"}`}
    >
      <span className="relative shrink-0 self-center py-3 md:py-3">
        {avatar}
        {unread > 0 && (
          <span className="absolute -right-1.5 top-1.5 md:top-2">
            <Badge count={unread} dot={dot} />
          </span>
        )}
      </span>
      <span className="flex min-w-0 flex-1 flex-col justify-center gap-1 border-b border-line py-3 pr-4 md:border-0 md:pr-3">
        <span className="flex items-baseline gap-2">
          <span className="min-w-0 flex-1 truncate text-[16px] leading-tight md:text-[14px]">{title}</span>
          <span className="shrink-0 text-[11px] text-[#b2b2b2]">{listTime(time)}</span>
        </span>
        <span className="truncate text-[13px] leading-tight text-[#9b9b9b] md:text-[12px]">
          {preview ? <WxText text={preview} size={16} /> : "\u00a0"}
        </span>
      </span>
    </button>
  );
}

function previewOf(row: Conversation) {
  const text = row.text || "";
  if (row.kind === "group" && row.sender_name) return `${row.sender_name}: ${text}`;
  return text;
}

export function ConversationList({
  rows,
  officialRows,
  showFolder,
  activePeer,
  unreadOf,
  onOpen,
  onOpenFolder,
  emptyText,
}: {
  rows: Conversation[];
  officialRows?: Conversation[];
  showFolder: boolean;
  activePeer: string;
  unreadOf: (peer: string) => number;
  onOpen: (peer: string, title: string) => void;
  onOpenFolder: () => void;
  emptyText: string;
}) {
  const mobile = useIsMobile();
  const size = mobile ? 48 : 40;

  type Entry = { type: "row"; row: Conversation } | { type: "folder"; latest: Conversation; unread: number };
  const entries: Entry[] = rows.map((row) => ({ type: "row", row }));
  if (showFolder && officialRows?.length) {
    const latest = officialRows.reduce((a, b) => ((b.create_time || 0) > (a.create_time || 0) ? b : a));
    const unread = officialRows.reduce((sum, row) => sum + unreadOf(row.peer), 0);
    entries.push({ type: "folder", latest, unread });
  }
  const timeOf = (e: Entry) => (e.type === "row" ? e.row.create_time : e.latest.create_time) || 0;
  entries.sort((a, b) => timeOf(b) - timeOf(a));

  if (!entries.length) return <Empty>{emptyText}</Empty>;

  return (
    <div className="bg-card md:bg-transparent">
      {entries.map((entry) => {
        if (entry.type === "folder") {
          return (
            <Row
              key={OFFICIAL_FOLDER}
              title="订阅号消息"
              preview={`${entry.latest.title}: ${entry.latest.text || ""}`}
              time={entry.latest.create_time}
              unread={entry.unread}
              dot
              active={activePeer === OFFICIAL_FOLDER}
              onClick={onOpenFolder}
              avatar={
                <span className="grid place-items-center rounded-md bg-[#2782d7] text-white" style={{ width: size, height: size }}>
                  <Newspaper size={size * 0.5} strokeWidth={1.7} />
                </span>
              }
            />
          );
        }
        const row = entry.row;
        return (
          <Row
            key={row.peer}
            title={row.title || row.peer}
            preview={previewOf(row)}
            time={row.create_time}
            unread={unreadOf(row.peer)}
            active={row.peer === activePeer}
            onClick={() => onOpen(row.peer, row.title)}
            avatar={<Avatar src={row.avatar} label={row.title || row.peer} size={size} />}
          />
        );
      })}
    </div>
  );
}
