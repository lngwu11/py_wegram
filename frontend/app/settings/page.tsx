"use client";

import { FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";

type Cfg = { ntfy_url: string; media?: { max_video_bytes?: number }; service?: { device_id?: string } };

export default function SettingsPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["config"], queryFn: () => api<Cfg>("/admin/api/config") });
  const cfg = query.data;
  if (!cfg) return <p className="text-sm text-muted">加载配置…</p>;
  const mb = Math.round((cfg.media?.max_video_bytes || 0) / 1024 / 1024);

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
    <div>
      <h1 className="font-[family-name:var(--font-source)] text-3xl">设置</h1>
      <form onSubmit={onSubmit} className="mt-6 max-w-xl space-y-4 rounded-2xl border border-line bg-card p-5">
        <label className="block text-xs text-muted">推送 Webhook（企微）
          <input name="ntfy" defaultValue={cfg.ntfy_url} className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-sm" />
        </label>
        <label className="block text-xs text-muted">固定设备 ID（失效后自动拉码）
          <input name="device" defaultValue={cfg.service?.device_id || ""} className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-sm" />
        </label>
        <label className="block text-xs text-muted">视频下载上限（MB，0 不限制）
          <input name="mb" defaultValue={mb} className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-sm" />
        </label>
        <div className="flex gap-2">
          <button className="rounded-lg bg-pine px-4 py-2 text-sm text-white">保存</button>
          <button type="button" className="rounded-lg border border-line px-4 py-2 text-sm" onClick={async () => {
            try {
              await api("/admin/api/notify/test", { method: "POST", body: "{}" });
              toast.success("测试推送已发出");
            } catch (error) {
              toast.error(error instanceof Error ? error.message : "推送失败");
            }
          }}>测试推送</button>
        </div>
      </form>
    </div>
  );
}
