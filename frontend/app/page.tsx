"use client";

import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { LoginFlow, StatusPayload } from "@/lib/types";
import { Body, Page, btnPlain, btnPrimary, inputCls } from "@/components/ui";

async function run(url: string, body: unknown = {}) {
  return api<LoginFlow>(url, { method: "POST", body: JSON.stringify(body) });
}

const ACTIVE_PHASES = new Set(["qr", "scan", "need_code", "opening_heartbeat"]);
const POLL_PHASES = new Set(["scan", "need_code"]);

const STEPS = [
  { id: "fetch_qr", label: "获取二维码" },
  { id: "wait_scan", label: "等待扫码" },
  { id: "wait_confirm", label: "手机确认" },
  { id: "verify", label: "安全验证" },
  { id: "heartbeat", label: "开启心跳" },
  { id: "online", label: "登录完成" },
] as const;

function beatTone(last: string) {
  if (!last || last === "无") return { text: "无心跳记录", cls: "text-muted" };
  if (/心跳多次失败|已停止连接|用户可能退出|关闭心跳/.test(last)) return { text: "已停止", cls: "text-clay" };
  if (/发送心跳成功|下次刷新时间|二次登录成功|自动二次登录已开启/.test(last)) return { text: "运行中", cls: "text-pine" };
  return { text: "待确认", cls: "text-warn" };
}

function loginTone(login: string | null | undefined, recovering: boolean) {
  if (recovering) return { text: "恢复中", cls: "bg-[#fff4e5] text-warn" };
  if (login === "online") return { text: "在线", cls: "bg-moss text-pine" };
  if (login === "offline") return { text: "离线", cls: "bg-[#fde8e8] text-clay" };
  return { text: "未知", cls: "bg-[#f2f2f2] text-muted" };
}

function phaseTone(phase: string) {
  if (phase === "online") return "text-pine";
  if (phase === "failed" || phase === "expired" || phase === "heartbeat_failed") return "text-clay";
  if (ACTIVE_PHASES.has(phase) || phase === "need_code") return "text-warn";
  return "text-muted";
}

function phaseLabel(login: string | null | undefined, recovering: boolean, phase: string, stepId: string) {
  if (recovering) return "恢复中";
  if (phase === "failed" || phase === "expired" || phase === "heartbeat_failed") return "需要处理";
  if (ACTIVE_PHASES.has(phase) || phase === "need_code") {
    const step = STEPS.find((item) => item.id === stepId);
    return step ? step.label : "登录中";
  }
  if (login === "online" || phase === "online") return "已登录";
  if (login === "offline") return "离线";
  return "尚未确认";
}

function currentStepId(flow: LoginFlow) {
  if (flow.phase === "online") return "online";
  if (flow.phase === "opening_heartbeat" || flow.phase === "heartbeat_failed") return "heartbeat";
  if (flow.phase === "need_code" || flow.needCode) return "verify";
  if (flow.step === "wait_confirm" || flow.scanStatus === 1) return "wait_confirm";
  if (flow.phase === "scan" || flow.phase === "expired") return "wait_scan";
  if (flow.phase === "qr" || flow.phase === "failed") return "fetch_qr";
  return "";
}

function stepIndex(stepId: string) {
  return STEPS.findIndex((item) => item.id === stepId);
}

function StatusPill({ text, cls }: { text: string; cls: string }) {
  return <span className={`inline-flex rounded px-1.5 py-0.5 text-xs font-medium ${cls}`}>{text}</span>;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-[13px] text-muted">{label}</dt>
      <dd className="min-w-0 text-[13px] text-ink">{children}</dd>
    </>
  );
}

export default function OverviewPage() {
  const client = useQueryClient();
  const [syncingLocal, setSyncingLocal] = useState(false);
  const status = useQuery({
    queryKey: ["status"],
    queryFn: () => api<StatusPayload>("/admin/api/status"),
    refetchInterval: (query) => {
      const data = query.state.data;
      const phase = data?.flow?.phase || "";
      if (data?.sync?.running || syncingLocal || data?.guard?.recovering || ACTIVE_PHASES.has(phase)) return 2000;
      return 8000;
    },
  });
  const beat = useQuery({
    queryKey: ["heartbeat"],
    queryFn: () => api<{ lastHeartbeat: string }>("/admin/api/heartbeat-log"),
    refetchInterval: 15000,
    enabled: !!status.data?.wxid,
  });
  const flow = status.data?.flow || {};
  const phase = flow.phase || "idle";
  const polling = POLL_PHASES.has(phase);
  const syncing = syncingLocal || !!status.data?.sync?.running;
  const recovering = !!status.data?.guard?.recovering;
  const lastBeat = beat.data?.lastHeartbeat || status.data?.lastHeartbeat || "";
  const beatInfo = beatTone(lastBeat);
  const heartbeatOk = beatInfo.text === "运行中";
  const loginInfo = loginTone(status.data?.login, recovering);
  const activeStep = currentStepId(flow);
  const activeIdx = stepIndex(activeStep);
  const stageText = phaseLabel(status.data?.login, recovering, phase, activeStep);
  const failed = phase === "failed" || phase === "expired" || phase === "heartbeat_failed";
  const viaQr = !!(flow.uuid || flow.scanStatus === 2 || flow.qrBase64);

  useQuery({
    queryKey: ["qr-poll"],
    queryFn: async () => {
      const next = await run("/admin/api/login/check");
      if (["online", "need_code", "failed", "expired", "heartbeat_failed", "opening_heartbeat"].includes(next.phase || "")) {
        await client.invalidateQueries({ queryKey: ["status"] });
      } else {
        client.setQueryData(["status"], (old: StatusPayload | undefined) => (old ? { ...old, flow: next } : old));
      }
      return next;
    },
    enabled: polling,
    refetchInterval: polling ? 2000 : false,
  });

  const hint = useMemo(() => {
    if (flow.message) return flow.message;
    if (recovering) return "自动恢复进行中，正在准备扫码登录";
    if (status.data?.login === "offline") return "当前离线。心跳已停止时请重新扫码登录";
    if (status.data?.login === "online") return "登录与心跳正常";
    return "尚未确认登录状态，可先开启心跳或扫码登录";
  }, [flow.message, recovering, status.data?.login]);

  async function act(task: () => Promise<unknown>, ok: string) {
    try {
      await task();
      toast.success(ok);
      await client.invalidateQueries({ queryKey: ["status"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "操作失败");
      await client.invalidateQueries({ queryKey: ["status"] });
    }
  }

  async function syncAll() {
    if (syncing) return;
    setSyncingLocal(true);
    const tip = toast.loading("正在同步通讯录与群名，请稍候…");
    try {
      const result = await api<{ ok?: boolean; message?: string }>("/admin/api/sync/all", { method: "POST", body: "{}" });
      if (result.ok === false) {
        toast.message(result.message || "同步进行中", { id: tip });
      } else {
        toast.success("同步完成", { id: tip });
      }
      await client.invalidateQueries({ queryKey: ["status"] });
      await client.invalidateQueries({ queryKey: ["contacts"] });
      await client.invalidateQueries({ queryKey: ["groups"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "同步失败", { id: tip });
    } finally {
      setSyncingLocal(false);
    }
  }

  const data = status.data;
  return (
    <Page title="运行状态" backHref="/me/">
      <Body>
        <div className="grid gap-2 md:mt-4 md:gap-4">
          <section className="bg-card p-4 md:rounded-lg md:border md:border-line">
            <div className="mb-4 flex items-start justify-between gap-3">
              <div>
                <h2 className="text-[15px] font-medium text-ink">运行状态</h2>
                <p className="mt-1 text-xs text-muted">账号、心跳和后台任务的当前情况</p>
              </div>
              <StatusPill text={loginInfo.text} cls={loginInfo.cls} />
            </div>
            <dl className="grid grid-cols-[76px_minmax(0,1fr)] gap-x-3 gap-y-3">
              <Row label="微信号">
                <span className="select-all font-medium">{data?.wxid || "待扫码登录"}</span>
              </Row>
              <Row label="协议服务">
                <span className="block truncate text-muted">{data?.baseurl || "—"}</span>
              </Row>
              <Row label="回调地址">
                <span className="block truncate text-muted">{data?.callback || "—"}</span>
              </Row>
              <Row label="消息队列">
                <span className={data?.queue ? "font-medium text-warn" : "text-pine"}>{data?.queue ?? "—"}</span>
              </Row>
              <Row label="登录阶段">
                <span className={`font-medium ${phaseTone(phase)}`}>{stageText}</span>
              </Row>
              <Row label="自动心跳">
                <div>
                  <span className={`font-medium ${beatInfo.cls}`}>{beatInfo.text}</span>
                  <p className="mt-1 break-all text-xs leading-5 text-muted">{lastBeat || "还没有心跳日志"}</p>
                </div>
              </Row>
              <Row label="自动恢复">
                <span className={recovering ? "font-medium text-warn" : "text-muted"}>{recovering ? "进行中，正在处理掉线恢复" : "空闲"}</span>
              </Row>
              <Row label="消息收录">
                <span className={data?.receiveMessages === false ? "font-medium text-warn" : "text-pine"}>
                  {data?.receiveMessages === false ? "已关闭，仅插件处理回调" : "开启"}
                </span>
              </Row>
              <Row label="资料同步">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className={syncing ? "font-medium text-warn" : data?.sync?.lastTs ? "text-ink" : "text-muted"}>
                    {syncing
                      ? data?.sync?.message || "同步中…"
                      : data?.sync?.lastTs
                        ? new Date((data.sync.lastTs || 0) * 1000).toLocaleString()
                        : "尚未同步"}
                  </span>
                  <button disabled={syncing} className="text-pine disabled:opacity-50" onClick={syncAll}>
                    {syncing ? "同步中…" : "立即同步"}
                  </button>
                </div>
              </Row>
            </dl>
          </section>

          <section className="bg-card p-4 md:rounded-lg md:border md:border-line">
            <div className="mb-4 flex items-start justify-between gap-3">
              <div>
                <h2 className="text-[15px] font-medium text-ink">登录恢复</h2>
                <p className="mt-1 text-xs text-muted">扫码流程会显示当前步骤，卡住时按提示处理</p>
              </div>
              <StatusPill
                text={failed ? "需要处理" : ACTIVE_PHASES.has(phase) ? "进行中" : phase === "online" ? "已完成" : "待操作"}
                cls={failed ? "bg-[#fde8e8] text-clay" : ACTIVE_PHASES.has(phase) ? "bg-[#fff4e5] text-warn" : phase === "online" ? "bg-moss text-pine" : "bg-[#f2f2f2] text-muted"}
              />
            </div>

            <ol className="mb-4 grid grid-cols-3 gap-2 md:grid-cols-6">
              {STEPS.map((step, index) => {
                const done = phase === "online" || (viaQr && activeIdx > index);
                const current = activeIdx === index && phase !== "online";
                const stuck = current && failed;
                return (
                  <li key={step.id} className="min-w-0">
                    <div
                      className={`mb-1 h-1 rounded-full ${
                        stuck ? "bg-clay" : done || current ? "bg-pine" : "bg-[#ececec]"
                      }`}
                    />
                    <p className={`truncate text-[11px] ${stuck ? "font-medium text-clay" : current ? "font-medium text-pine" : done ? "text-ink" : "text-muted"}`}>
                      {index + 1}. {step.label}
                    </p>
                  </li>
                );
              })}
            </ol>

            <div className={`mb-4 rounded-md px-3 py-2.5 text-sm leading-6 ${failed ? "bg-[#fde8e8] text-clay" : ACTIVE_PHASES.has(phase) ? "bg-[#fff8ee] text-warn" : phase === "online" ? "bg-moss text-pine" : "bg-[#f7f7f7] text-ink"}`}>
              <p className="font-medium">{hint}</p>
              {phase === "scan" && flow.scanStatus === 1 && <p className="mt-1 text-xs opacity-80">当前卡在手机确认。若手机没有弹窗，请重新获取二维码。</p>}
              {phase === "need_code" && <p className="mt-1 text-xs opacity-80">完成验证前不要关闭本页，系统会继续自动检测。</p>}
              {phase === "opening_heartbeat" && <p className="mt-1 text-xs opacity-80">扫码已经成功，正在拉起自动心跳，这一步可能需要几秒到几十秒。</p>}
              {phase === "heartbeat_failed" && <p className="mt-1 text-xs opacity-80">{viaQr ? "扫码已完成，但心跳没有起来。可先点「开启心跳」。" : "心跳没有起来。可先重试「开启心跳」；若协议服务未启动，请先恢复协议服务。"}</p>}
              {phase === "expired" && <p className="mt-1 text-xs opacity-80">旧二维码不能继续使用，请重新获取。</p>}
              {polling && <p className="mt-1 text-xs opacity-80">正在自动检测，无需反复点击。</p>}
            </div>

            <label className="mb-1 block text-xs text-muted">固定设备 ID</label>
            <input id="device-id" defaultValue={data?.deviceId || ""} className={`${inputCls} mb-3`} placeholder="与首次扫码设备一致" />
            <div className="flex flex-wrap gap-2">
              <button
                className={`${btnPrimary} disabled:cursor-not-allowed disabled:opacity-50`}
                disabled={!data?.wxid || ACTIVE_PHASES.has(phase) || heartbeatOk}
                onClick={() =>
                  act(async () => {
                    const next = await run("/admin/api/heartbeat");
                    if (next.phase !== "online") throw new Error(next.message || "开启心跳失败");
                    return next;
                  }, "心跳已开启")
                }
              >
                开启心跳
              </button>
              <button
                className={`${btnPlain} disabled:cursor-not-allowed disabled:opacity-50`}
                disabled={heartbeatOk}
                onClick={() =>
                  act(async () => {
                    const deviceId = (document.getElementById("device-id") as HTMLInputElement).value.trim();
                    const next = await run("/admin/api/login/qr", { deviceId });
                    if (next.phase === "failed") throw new Error(next.message || "获取二维码失败");
                    return next;
                  }, "已获取二维码")
                }
              >
                获取二维码
              </button>
            </div>

            {flow.officialUrl && (
              <p className="mt-3 break-all text-xs leading-5">
                <span className="text-muted">安全验证链接：</span>
                <a className="text-pine underline" href={flow.officialUrl} target="_blank" rel="noreferrer">
                  {flow.officialUrl}
                </a>
              </p>
            )}

            {flow.qrBase64 && (
              <div className="mt-4 flex flex-col items-start gap-2">
                <img alt="登录二维码" src={flow.qrBase64} className="h-52 w-52 rounded-lg border border-line bg-white p-2" />
                <p className="text-xs text-muted">{phase === "need_code" ? "如页面返回了验证二维码，请按上方提示完成验证。" : "请使用手机微信扫码。"}</p>
              </div>
            )}

            {flow.needCode && !flow.officialUrl && (
              <div className="mt-4 flex gap-2">
                <input id="sms-code" className={inputCls} placeholder="验证码" />
                <button
                  className={`${btnPrimary} shrink-0`}
                  onClick={() =>
                    act(async () => {
                      const code = (document.getElementById("sms-code") as HTMLInputElement).value;
                      await run("/admin/api/login/code", { code });
                    }, "验证码已提交")
                  }
                >
                  提交
                </button>
              </div>
            )}
          </section>
        </div>
      </Body>
    </Page>
  );
}
