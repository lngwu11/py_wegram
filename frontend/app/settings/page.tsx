"use client";

import { FormEvent, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, currentAccount, setCurrentAccount } from "@/lib/api";
import type { AccountsPayload } from "@/lib/types";
import { Body, Empty, Page, btnPlain, btnPrimary, inputCls } from "@/components/ui";

type Cfg = {
  ntfy_url: string;
  media?: { max_video_bytes?: number };
  service?: { device_id?: string; baseurl?: string; wxid?: string };
  account?: { id: string; wxid: string; pending?: boolean };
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
  const active = currentAccount() || accounts.data?.current || "";
  const current = (accounts.data?.items || []).find((item) => item.id === active);

  useEffect(() => {
    if (!cfg) return;
    setBaseurl(cfg.service?.baseurl || "");
    setDeviceId(cfg.service?.device_id || "");
    setNtfyUrl(cfg.ntfy_url || "");
    setVideoMb(String(Math.round((cfg.media?.max_video_bytes || 0) / 1024 / 1024)));
  }, [cfg]);

  function switchAccount(id: string) {
    if (!id || id === active) return;
    setCurrentAccount(id);
    location.reload();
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
              <button
                key={item.id}
                type="button"
                onClick={() => switchAccount(item.id)}
                className={`flex w-full items-center justify-between rounded-md border px-3 py-2 text-left text-sm ${item.id === active ? "border-pine text-pine" : "border-line text-ink"}`}
              >
                <span>{item.wxid || "待扫码登录"}</span>
                <span className="text-xs text-muted">{item.id === active ? "当前" : "切换"}</span>
              </button>
            ))}
          </div>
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
    </Page>
  );
}
