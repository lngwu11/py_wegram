"use client";

import { FormEvent, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, currentAccount, setCurrentAccount } from "@/lib/api";
import type { AccountsPayload } from "@/lib/types";
import { Body, Empty, Page, Sheet, Switch, btnPlain, btnPrimary, inputCls } from "@/components/ui";

type Cfg = {
  ntfy_url: string;
  receive_messages?: boolean;
  media?: { max_video_bytes?: number };
  service?: { device_id?: string; baseurl?: string; wxid?: string };
  account?: { id: string; wxid: string; pending?: boolean; receiveMessages?: boolean };
};

export default function SettingsPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["config"], queryFn: () => api<Cfg>("/admin/api/config") });
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: () => api<AccountsPayload>("/admin/api/accounts") });
  const cfg = query.data;
  const [accountBase, setAccountBase] = useState("");
  const [baseurl, setBaseurl] = useState("");
  const [deviceId, setDeviceId] = useState("");
  const [ntfyUrl, setNtfyUrl] = useState("");
  const [videoMb, setVideoMb] = useState("20");
  const [receiveMessages, setReceiveMessages] = useState(true);
  const [removing, setRemoving] = useState<{ id: string; label: string } | null>(null);
  const [busyRemove, setBusyRemove] = useState(false);
  const active = currentAccount() || accounts.data?.current || "";
  const current = (accounts.data?.items || []).find((item) => item.id === active);

  useEffect(() => {
    if (!cfg) return;
    setBaseurl(cfg.service?.baseurl || "");
    setDeviceId(cfg.service?.device_id || "");
    setNtfyUrl(cfg.ntfy_url || "");
    setVideoMb(String(Math.round((cfg.media?.max_video_bytes || 0) / 1024 / 1024)));
    setReceiveMessages(cfg.receive_messages !== false);
  }, [cfg]);

  function switchAccount(id: string) {
    if (!id || id === active) return;
    setCurrentAccount(id);
    location.reload();
  }

  async function removeAccount() {
    if (!removing || busyRemove) return;
    setBusyRemove(true);
    try {
      const result = await api<{ ok: boolean; current?: string; message?: string }>(
        "/admin/api/accounts/" + encodeURIComponent(removing.id),
        { method: "DELETE" }
      );
      toast.success("已移除登录位置，本地记录已保留");
      setRemoving(null);
      if (result.current) setCurrentAccount(result.current);
      else if (removing.id === active) setCurrentAccount("");
      location.reload();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "移除失败");
    } finally {
      setBusyRemove(false);
    }
  }

  async function addAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      const result = await api<{ ok: boolean; item?: { id: string }; message?: string }>("/admin/api/accounts", {
        method: "POST",
        body: JSON.stringify({ baseurl: accountBase.trim() }),
      });
      toast.success("已添加待登录位置。可先保存协议地址、设备 ID 和推送地址，再扫码登录微信");
      setAccountBase("");
      if (result.item?.id) setCurrentAccount(result.item.id);
      location.reload();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "添加失败");
    }
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await api("/admin/api/config", {
        method: "PUT",
        body: JSON.stringify({
          baseurl: baseurl.trim(),
          device_id: deviceId.trim(),
          ntfy_url: ntfyUrl.trim(),
          receive_messages: receiveMessages,
          media: { max_video_bytes: Math.max(0, Number(videoMb) || 0) * 1024 * 1024 },
        }),
      });
      toast.success(current?.wxid ? "已保存" : "已保存，扫码登录后会归到对应微信号");
      client.invalidateQueries({ queryKey: ["config"] });
      client.invalidateQueries({ queryKey: ["accounts"] });
      client.invalidateQueries({ queryKey: ["status"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "保存失败");
    }
  }

  return (
    <Page title="设置" backHref="/me/">
      <Body>
        <section className="mt-2 space-y-3 bg-card p-4 md:mt-4 md:rounded-lg md:border md:border-line md:p-5">
          <h2 className="text-[15px] font-medium text-ink">登录位置</h2>
          <p className="text-xs text-muted">扫码前还没有微信号。先登录管理台，配置协议地址、设备 ID、推送地址和视频下载上限，再扫码登录微信。</p>
          <div className="space-y-2">
            {(accounts.data?.items || []).map((item) => (
              <div
                key={item.id}
                className={`flex items-center gap-2 rounded-md border px-3 py-2 text-sm ${item.id === active ? "border-pine text-pine" : "border-line text-ink"}`}
              >
                <button type="button" onClick={() => switchAccount(item.id)} className="flex min-w-0 flex-1 items-center justify-between text-left">
                  <span className="truncate">{item.wxid || "待扫码登录"}</span>
                  <span className="ml-2 shrink-0 text-xs text-muted">
                    {item.receiveMessages === false ? "仅插件 · " : ""}
                    {item.id === active ? "当前" : "切换"}
                  </span>
                </button>
                <button
                  type="button"
                  className="shrink-0 text-xs text-clay"
                  onClick={() => setRemoving({ id: item.id, label: item.wxid || "待扫码登录" })}
                >
                  移除
                </button>
              </div>
            ))}
          </div>
          {(accounts.data?.detached || []).length > 0 && (
            <div className="space-y-2">
              <p className="text-xs text-muted">已移除，本地记录仍保留，可恢复后继续使用。</p>
              {(accounts.data?.detached || []).map((item) => (
                <div key={item.id} className="flex items-center justify-between rounded-md border border-line px-3 py-2 text-sm text-ink">
                  <span className="truncate">{item.wxid || "待扫码登录"}</span>
                  <button
                    type="button"
                    className="shrink-0 text-xs text-pine"
                    onClick={async () => {
                      try {
                        const result = await api<{ ok: boolean; item?: { id: string }; message?: string }>(
                          "/admin/api/accounts/" + encodeURIComponent(item.id) + "/restore",
                          { method: "POST", body: "{}" }
                        );
                        toast.success("已恢复登录位置");
                        if (result.item?.id) setCurrentAccount(result.item.id);
                        location.reload();
                      } catch (error) {
                        toast.error(error instanceof Error ? error.message : "恢复失败");
                      }
                    }}
                  >
                    恢复
                  </button>
                </div>
              ))}
            </div>
          )}
          <form onSubmit={addAccount} className="space-y-2">
            <label className="block text-xs text-muted">
              新登录位置的协议服务地址
              <input value={accountBase} onChange={(e) => setAccountBase(e.target.value)} className={`${inputCls} mt-1`} placeholder="留空则沿用默认 BASE_URL" />
            </label>
            <button className={btnPlain} type="submit">添加登录位置</button>
          </form>
        </section>
        {!cfg ? (
          <Empty>加载配置…</Empty>
        ) : (
          <form onSubmit={onSubmit} className="mt-2 space-y-4 bg-card p-4 md:mt-4 md:rounded-lg md:border md:border-line md:p-5">
            <h2 className="text-[15px] font-medium text-ink">{current?.wxid ? "当前微信号配置" : "扫码前配置"}</h2>
            <p className="text-xs text-muted">
              {current?.wxid ? `当前微信号：${current.wxid}。猜成语和抢红包在插件页按这个微信号配置。` : "还没有微信账号。下面这些项会先保存在待登录位置，扫码成功后再归到对应微信号。猜成语和抢红包也按这个登录位置保存。"}
            </p>
            <label className="block text-xs text-muted">
              协议服务地址
              <input value={baseurl} onChange={(e) => setBaseurl(e.target.value)} className={`${inputCls} mt-1`} />
            </label>
            <label className="block text-xs text-muted">
              固定设备 ID（失效后自动拉码）
              <input value={deviceId} onChange={(e) => setDeviceId(e.target.value)} className={`${inputCls} mt-1`} />
            </label>
            <label className="block text-xs text-muted">
              推送地址（企微）
              <input value={ntfyUrl} onChange={(e) => setNtfyUrl(e.target.value)} className={`${inputCls} mt-1`} />
            </label>
            <div className="flex items-start justify-between gap-3 rounded-md border border-line px-3 py-2.5">
              <div className="min-w-0">
                <p className="text-sm text-ink">接收消息</p>
                <p className="mt-1 text-xs leading-5 text-muted">
                  开启后收录聊天、下载媒体并显示在消息页。关闭后仍接收回调供插件使用，新消息不入库、不下载、不出现在会话里。
                </p>
              </div>
              <Switch checked={receiveMessages} onChange={setReceiveMessages} />
            </div>
            <label className="block text-xs text-muted">
              视频下载上限（MB，0 不限制）
              <input value={videoMb} onChange={(e) => setVideoMb(e.target.value)} inputMode="numeric" className={`${inputCls} mt-1`} />
            </label>
            <div className="flex gap-2">
              <button className={btnPrimary}>保存</button>
              <button
                type="button"
                className={btnPlain}
                onClick={async () => {
                  try {
                    await api("/admin/api/notify/test", { method: "POST", body: "{}" });
                    toast.success("测试推送已发出");
                  } catch (error) {
                    toast.error(error instanceof Error ? error.message : "推送失败");
                  }
                }}
              >
                测试推送
              </button>
            </div>
          </form>
        )}
      </Body>
      <Sheet open={!!removing} onClose={() => !busyRemove && setRemoving(null)} title="移除登录位置">
        <p className="text-sm leading-6 text-ink">
          确定移除「{removing?.label}」？该位置会从管理台消失，本地聊天记录、通讯录和插件配置会保留，之后可恢复，或扫码登录同一微信号继续使用。微信客户端上的登录不会自动退出。
        </p>
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" className={btnPlain} disabled={busyRemove} onClick={() => setRemoving(null)}>
            取消
          </button>
          <button type="button" className="rounded-md bg-clay px-4 py-2 text-sm text-white disabled:opacity-50" disabled={busyRemove} onClick={() => void removeAccount()}>
            {busyRemove ? "正在移除…" : "确认移除"}
          </button>
        </div>
      </Sheet>
    </Page>
  );
}
