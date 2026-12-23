"use client";

import { FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { Body, Empty, Page, btnPlain, btnPrimary, inputCls } from "@/components/ui";

type Cfg = { ntfy_url: string; media?: { max_video_bytes?: number }; service?: { device_id?: string } };

export default function SettingsPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["config"], queryFn: () => api<Cfg>("/admin/api/config") });
  const cfg = query.data;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await api("/admin/api/config", {
        method: "PUT",
        body: JSON.stringify({
          ntfy_url: String(form.get("ntfy") || "").trim(),
          device_id: String(form.get("device") || "").trim(),
          media: { max_video_bytes: Math.max(0, Number(form.get("mb")) || 0) * 1024 * 1024 },
        }),
      });
      toast.success("已保存，约 3 秒后生效");
      client.invalidateQueries({ queryKey: ["config"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "保存失败");
    }
  }

  return (
    <Page title="设置" backHref="/me/">
      <Body>
        {!cfg ? (
          <Empty>加载配置…</Empty>
        ) : (
          <form onSubmit={onSubmit} className="mt-2 space-y-4 bg-card p-4 md:mt-4 md:rounded-lg md:border md:border-line md:p-5">
            <label className="block text-xs text-muted">
              推送 Webhook（企微）
              <input name="ntfy" defaultValue={cfg.ntfy_url} className={`${inputCls} mt-1`} />
            </label>
            <label className="block text-xs text-muted">
              固定设备 ID（失效后自动拉码）
              <input name="device" defaultValue={cfg.service?.device_id || ""} className={`${inputCls} mt-1`} />
            </label>
            <label className="block text-xs text-muted">
              视频下载上限（MB，0 不限制）
              <input name="mb" inputMode="numeric" defaultValue={Math.round((cfg.media?.max_video_bytes || 0) / 1024 / 1024)} className={`${inputCls} mt-1`} />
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
