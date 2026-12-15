"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { LoginFlow, StatusPayload } from "@/lib/types";

async function run(url: string, body: unknown = {}) {
  return api<LoginFlow>(url, { method: "POST", body: JSON.stringify(body) });
}

export default function OverviewPage() {
  const client = useQueryClient();
  const status = useQuery({
    queryKey: ["status"],
    queryFn: () => api<StatusPayload>("/admin/api/status"),
  });
  const beat = useQuery({
    queryKey: ["heartbeat"],
    queryFn: () => api<{ lastHeartbeat: string }>("/admin/api/heartbeat-log"),
    refetchInterval: 20000,
  });
  const flow = status.data?.flow || {};
  const scanning = flow.phase === "scan";

  useQuery({
    queryKey: ["qr-poll"],
    queryFn: async () => {
      const next = await run("/admin/api/login/check");
      if (["online", "need_code", "failed", "heartbeat_failed"].includes(next.phase || "")) {
        await client.invalidateQueries({ queryKey: ["status"] });
      } else {
        client.setQueryData(["status"], (old: StatusPayload | undefined) => old ? { ...old, flow: next } : old);
      }
      return next;
    },
    enabled: scanning,
    refetchInterval: scanning ? 2000 : false,
  });

  async function act(task: () => Promise<unknown>, ok: string) {
    try {
      await task();
      toast.success(ok);
      await client.invalidateQueries({ queryKey: ["status"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "操作失败");
    }
  }

  const data = status.data;
  return (
    <div>
      <h1 className="font-[family-name:var(--font-source)] text-3xl">概览</h1>
      <p className="mt-1 text-sm text-muted">登录、心跳和自动恢复</p>
      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <section className="rounded-2xl border border-line bg-card p-5">
          <h2 className="mb-4 text-sm font-medium text-muted">运行状态</h2>
          <dl className="grid grid-cols-[88px_1fr] gap-y-2 text-sm">
            <dt className="text-muted">wxid</dt><dd className="truncate">{data?.wxid || "—"}</dd>
            <dt className="text-muted">wechat861</dt><dd className="truncate">{data?.baseurl || "—"}</dd>
            <dt className="text-muted">回调</dt><dd className="truncate">{data?.callback || "—"}</dd>
            <dt className="text-muted">队列</dt><dd>{data?.queue ?? "—"}</dd>
            <dt className="text-muted">阶段</dt><dd>{flow.phase || "空闲"} {flow.message || ""}</dd>
            <dt className="text-muted">心跳</dt><dd>{beat.data?.lastHeartbeat || data?.lastHeartbeat || "无"}</dd>
            <dt className="text-muted">自动恢复</dt>
            <dd>{data?.guard?.recovering ? "进行中" : "空闲"}</dd>
            <dt className="text-muted">资料同步</dt>
            <dd>
              {data?.sync?.lastTs
                ? new Date((data.sync.lastTs || 0) * 1000).toLocaleString()
                : "尚未同步"}
              <button
                className="ml-2 text-pine"
                onClick={() => act(async () => {
                  await api("/admin/api/sync/all", { method: "POST", body: "{}" });
                }, "已触发同步")}
              >
                立即同步
              </button>
            </dd>
          </dl>
        </section>
        <section className="rounded-2xl border border-line bg-card p-5">
          <h2 className="mb-4 text-sm font-medium text-muted">登录恢复</h2>
          <label className="mb-1 block text-xs text-muted">固定设备 ID</label>
          <input id="device-id" defaultValue={data?.deviceId || ""} className="mb-3 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm" placeholder="与首次扫码设备一致" />
          <div className="flex flex-wrap gap-2">
            <button className="rounded-lg bg-pine px-3 py-2 text-sm text-white" onClick={() => act(() => run("/admin/api/login/twice"), "已发起二次登录")}>二次登录并开心跳</button>
            <button className="rounded-lg border border-line px-3 py-2 text-sm" onClick={() => act(async () => {
              const deviceId = (document.getElementById("device-id") as HTMLInputElement).value.trim();
              await run("/admin/api/login/qr", { deviceId });
            }, "已获取二维码")}>获取二维码</button>
            <button className="rounded-lg border border-line px-3 py-2 text-sm" onClick={() => act(() => run("/admin/api/heartbeat"), "已请求开启心跳")}>开启心跳</button>
          </div>
          {scanning && <p className="mt-3 text-xs text-muted">正在自动检测扫码，无需反复点击。</p>}
          {flow.qrBase64 && <img alt="登录二维码" src={flow.qrBase64} className="mt-4 h-52 w-52 rounded-lg border border-line bg-white p-2" />}
          {flow.needCode && (
            <div className="mt-4 flex gap-2">
              <input id="sms-code" className="flex-1 rounded-lg border border-line px-3 py-2 text-sm" placeholder="验证码" />
              <button className="rounded-lg bg-pine px-3 py-2 text-sm text-white" onClick={() => act(async () => {
                const code = (document.getElementById("sms-code") as HTMLInputElement).value;
                await run("/admin/api/login/code", { code });
              }, "验证码已提交")}>提交</button>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
