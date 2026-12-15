"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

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

function when(ts: number) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString();
}

function statusLabel(status: string) {
  if (status === "ok") return "已抢到";
  if (status === "skipped") return "已跳过";
  return "失败";
}

export default function HongbaoPage() {
  const [status, setStatus] = useState<"" | "ok" | "skipped" | "failed">("ok");
  const [page, setPage] = useState(1);
  const stats = useQuery({
    queryKey: ["hongbao-stats"],
    queryFn: () => api<Stats>("/admin/api/hongbao/stats"),
  });
  const list = useQuery({
    queryKey: ["hongbao", status, page],
    queryFn: () => api<List>(`/admin/api/hongbao?status=${status}&page=${page}&size=50`),
  });
  const data = stats.data;

  return (
    <div>
      <h1 className="font-[family-name:var(--font-source)] text-3xl">红包</h1>
      <p className="mt-1 text-sm text-muted">只统计抢到的金额。跳过和失败可在列表里查看原因。</p>
      <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="今日金额" value={`${data?.todayAmountYuan || "0.00"} 元`} hint={`${data?.todayCount || 0} 个`} />
        <Stat label="累计金额" value={`${data?.totalAmountYuan || "0.00"} 元`} hint={`${data?.totalCount || 0} 个`} />
        <Stat label="今日个数" value={String(data?.todayCount || 0)} />
        <Stat label="累计个数" value={String(data?.totalCount || 0)} />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <section className="rounded-2xl border border-line bg-card p-5">
          <h2 className="mb-3 text-sm font-medium text-muted">按群</h2>
          {(data?.byGroup || []).length === 0 && <p className="text-sm text-muted">还没有抢到的记录</p>}
          <ul className="space-y-2 text-sm">
            {(data?.byGroup || []).map((row) => (
              <li key={row.name} className="flex items-baseline justify-between gap-3">
                <span className="truncate">{row.name}</span>
                <span className="shrink-0 text-muted">{row.amountYuan} 元 · {row.count} 个</span>
              </li>
            ))}
          </ul>
        </section>
        <section className="rounded-2xl border border-line bg-card p-5">
          <h2 className="mb-3 text-sm font-medium text-muted">按天</h2>
          {(data?.byDay || []).length === 0 && <p className="text-sm text-muted">还没有抢到的记录</p>}
          <ul className="space-y-2 text-sm">
            {(data?.byDay || []).map((row) => (
              <li key={row.day} className="flex items-baseline justify-between gap-3">
                <span>{row.day}</span>
                <span className="text-muted">{row.amountYuan} 元 · {row.count} 个</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
      <div className="mt-6 flex flex-wrap gap-2">
        {STATUS.map((item) => (
          <button
            key={item.label}
            className={`rounded-full border px-3 py-1 text-sm ${status === item.id ? "border-pine bg-pine text-white" : "border-line bg-card"}`}
            onClick={() => { setStatus(item.id); setPage(1); }}
          >
            {item.label}
          </button>
        ))}
      </div>
      <p className="mt-3 text-sm text-muted">共 {list.data?.total || 0} 条</p>
      <div className="mt-3 overflow-auto rounded-2xl border border-line bg-card">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-muted">
            <tr>
              <th className="px-4 py-3">时间</th>
              <th>群</th>
              <th>发送者</th>
              <th>金额</th>
              <th>已领</th>
              <th>结果</th>
            </tr>
          </thead>
          <tbody>
            {(list.data?.items || []).map((item) => (
              <tr key={item.id} className="border-t border-line">
                <td className="whitespace-nowrap px-4 py-3 text-muted">{when(item.created_at)}</td>
                <td>{item.chatroom_name || item.chatroom_id}</td>
                <td>{item.sender_name || item.sender_wxid}</td>
                <td>{item.status === "ok" ? `${item.amountYuan}/${item.totalAmountYuan}` : "—"}</td>
                <td>{item.total_num ? `${item.rec_num}/${item.total_num}` : "—"}</td>
                <td>
                  <span className={item.status === "ok" ? "text-pine" : item.status === "failed" ? "text-clay" : "text-muted"}>
                    {statusLabel(item.status)}
                  </span>
                  {item.message && item.status !== "ok" && <div className="text-xs text-muted">{item.message}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex gap-2 text-sm">
        <button disabled={page <= 1} className="rounded-md border border-line px-3 py-1" onClick={() => setPage((p) => p - 1)}>上一页</button>
        <button disabled={(list.data?.items.length || 0) < 50} className="rounded-md border border-line px-3 py-1" onClick={() => setPage((p) => p + 1)}>下一页</button>
      </div>
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <section className="rounded-2xl border border-line bg-card px-4 py-3">
      <div className="text-xs text-muted">{label}</div>
      <div className="mt-1 font-[family-name:var(--font-source)] text-2xl">{value}</div>
      {hint && <div className="text-xs text-muted">{hint}</div>}
    </section>
  );
}
