"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { fullTime } from "@/lib/nav";
import { Body, CellGroup, Empty, Page, Pager } from "@/components/ui";

type Item = {
  id: number;
  created_at: number;
  status: string;
  chatroom_name: string;
  chatroom_id: string;
  sender_name: string;
  sender_wxid: string;
  amountYuan: string;
  totalAmountYuan: string;
  rec_num: number;
  total_num: number;
  message: string;
};

type List = { total: number; page: number; size: number; items: Item[] };

type Stats = {
  todayCount: number;
  todayAmountYuan: string;
  totalCount: number;
  totalAmountYuan: string;
  byGroup: { name: string; count: number; amountYuan: string }[];
  byDay: { day: string; count: number; amountYuan: string }[];
};

const STATUS: { id: "" | "ok" | "skipped" | "failed"; label: string }[] = [
  { id: "ok", label: "已抢到" },
  { id: "", label: "全部" },
  { id: "skipped", label: "已跳过" },
  { id: "failed", label: "失败" },
];

const SIZE = 50;

function statusLabel(status: string) {
  if (status === "ok") return "已抢到";
  if (status === "skipped") return "已跳过";
  return "失败";
}

export default function HongbaoPage() {
  const [status, setStatus] = useState<"" | "ok" | "skipped" | "failed">("ok");
  const [page, setPage] = useState(1);
  const [tab, setTab] = useState<"group" | "day">("group");
  const stats = useQuery({
    queryKey: ["hongbao-stats"],
    queryFn: () => api<Stats>("/admin/api/hongbao/stats"),
  });
  const list = useQuery({
    queryKey: ["hongbao", status, page],
    queryFn: () => api<List>(`/admin/api/hongbao?status=${status}&page=${page}&size=${SIZE}`),
  });
  const data = stats.data;
  const breakdown = tab === "group" ? data?.byGroup || [] : (data?.byDay || []).map((row) => ({ name: row.day, count: row.count, amountYuan: row.amountYuan }));

  return (
    <Page title="红包记录" backHref="/discover/">
      <Body className="md:max-w-4xl">
        <div className="bg-[#fa5151] px-6 py-6 text-white md:mt-4 md:rounded-lg">
          <div className="text-sm opacity-80">今日抢到</div>
          <div className="mt-1 text-[32px] font-medium leading-none">
            {data?.todayAmountYuan || "0.00"}
            <span className="ml-1 text-base font-normal">元</span>
          </div>
          <div className="mt-4 grid grid-cols-3 gap-2 text-sm">
            <Stat label="今日个数" value={String(data?.todayCount || 0)} />
            <Stat label="累计金额" value={`${data?.totalAmountYuan || "0.00"}`} />
            <Stat label="累计个数" value={String(data?.totalCount || 0)} />
          </div>
        </div>

        <CellGroup
          title={
            <span className="flex gap-4">
              <button className={tab === "group" ? "text-ink" : ""} onClick={() => setTab("group")}>按群</button>
              <button className={tab === "day" ? "text-ink" : ""} onClick={() => setTab("day")}>按天</button>
            </span>
          }
        >
          {breakdown.map((row) => (
            <div key={row.name} className="flex items-baseline gap-3 px-4 py-3 text-[15px]">
              <span className="min-w-0 flex-1 truncate">{row.name}</span>
              <span className="shrink-0 text-sm text-muted">{row.count} 个</span>
              <span className="w-20 shrink-0 text-right">{row.amountYuan} 元</span>
            </div>
          ))}
          {!breakdown.length && <Empty>还没有抢到的记录</Empty>}
        </CellGroup>

        <div className="no-scrollbar mt-4 flex gap-2 overflow-x-auto px-4 md:px-0">
          {STATUS.map((item) => (
            <button
              key={item.label}
              className={`shrink-0 rounded-full px-3.5 py-1 text-sm ${status === item.id ? "bg-pine text-white" : "bg-card text-ink"}`}
              onClick={() => {
                setStatus(item.id);
                setPage(1);
              }}
            >
              {item.label}
            </button>
          ))}
        </div>
        <CellGroup title={`明细 · 共 ${list.data?.total || 0} 条`}>
          {(list.data?.items || []).map((item) => (
            <div key={item.id} className="flex items-center gap-3 px-4 py-3">
              <div className="min-w-0 flex-1">
                <div className="truncate text-[15px]">{item.chatroom_name || item.chatroom_id}</div>
                <div className="truncate text-xs text-[#9b9b9b]">
                  {item.sender_name || item.sender_wxid} · {fullTime(item.created_at)}
                  {item.total_num ? ` · 已领 ${item.rec_num}/${item.total_num}` : ""}
                </div>
                {item.message && item.status !== "ok" && <div className="truncate text-xs text-[#b2b2b2]">{item.message}</div>}
              </div>
              <div className="shrink-0 text-right">
                {item.status === "ok" ? (
                  <>
                    <div className="text-[16px] font-medium text-[#e6a23c]">{item.amountYuan}</div>
                    <div className="text-[11px] text-[#b2b2b2]">共 {item.totalAmountYuan}</div>
                  </>
                ) : (
                  <span className={`text-sm ${item.status === "failed" ? "text-clay" : "text-muted"}`}>{statusLabel(item.status)}</span>
                )}
              </div>
            </div>
          ))}
          {!list.data?.items?.length && <Empty>{list.isLoading ? "加载中…" : "没有记录"}</Empty>}
        </CellGroup>
        <Pager page={page} total={list.data?.total || 0} size={SIZE} onChange={setPage} />
      </Body>
    </Page>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-xs opacity-75">{label}</div>
      <div className="mt-0.5 text-[16px]">{value}</div>
    </div>
  );
}
