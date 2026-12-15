"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { PluginItem } from "@/lib/types";

const DAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];

export default function PluginsPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["plugins"], queryFn: () => api<PluginItem[]>("/admin/api/plugins") });

  async function save(id: string, enabled: boolean, config: Record<string, unknown>) {
    await api("/admin/api/plugins/" + id, { method: "PUT", body: JSON.stringify({ enabled, config }) });
    toast.success("已保存");
    client.invalidateQueries({ queryKey: ["plugins"] });
  }

  return (
    <div className="space-y-4">
      <h1 className="font-[family-name:var(--font-source)] text-3xl">插件</h1>
      {(query.data || []).map((item) => (
        <PluginCard key={item.id} item={item} onSave={save} />
      ))}
    </div>
  );
}

function PluginCard({ item, onSave }: { item: PluginItem; onSave: (id: string, enabled: boolean, config: Record<string, unknown>) => Promise<void> }) {
  const [enabled, setEnabled] = useState(item.enabled);
  return (
    <section className="rounded-2xl border border-line bg-card p-5">
      <div className="mb-4 flex items-center gap-3">
        <h2 className="text-lg">{item.name}</h2>
        <span className={`rounded-full px-2 py-0.5 text-xs ${enabled ? "bg-moss text-pine" : "bg-line text-muted"}`}>{enabled ? "运行中" : "已停止"}</span>
        <button className="ml-auto rounded-lg border border-line px-3 py-1.5 text-sm" onClick={() => {
          const next = !enabled;
          setEnabled(next);
          onSave(item.id, next, item.config);
        }}>{enabled ? "停止" : "启用"}</button>
      </div>
      {item.id === "qhb" ? <QhbForm item={item} enabled={enabled} onSave={onSave} /> : <CcyForm item={item} enabled={enabled} onSave={onSave} />}
    </section>
  );
}

function QhbForm({ item, enabled, onSave }: { item: PluginItem; enabled: boolean; onSave: (id: string, enabled: boolean, config: Record<string, unknown>) => Promise<void> }) {
  const initial = ((item.config.blacklist as string[]) || []).join("\n");
  const [text, setText] = useState(initial);
  const tags = text.split(/\n|,/).map((s) => s.trim()).filter(Boolean);
  return (
    <div>
      <p className="mb-2 text-xs text-muted">群名包含这些文字时不抢，一行一个。</p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={4} className="w-full rounded-lg border border-line px-3 py-2 text-sm" />
      <div className="mt-2 flex flex-wrap gap-2">
        {tags.map((tag) => <span key={tag} className="rounded-full bg-paper px-2 py-0.5 text-xs">{tag}</span>)}
      </div>
      <button className="mt-3 rounded-lg bg-pine px-3 py-2 text-sm text-white" onClick={() => onSave(item.id, enabled, { blacklist: tags })}>保存配置</button>
    </div>
  );
}

function CcyForm({ item, enabled, onSave }: { item: PluginItem; enabled: boolean; onSave: (id: string, enabled: boolean, config: Record<string, unknown>) => Promise<void> }) {
  const cfg = item.config;
  const [wxids, setWxids] = useState(((cfg.saveimg_wxids as string[]) || []).join("\n"));
  const [img, setImg] = useState(((cfg.img_time_range as string[]) || ["", ""]).join(","));
  const [text, setText] = useState(((cfg.text_time_range as string[]) || ["", ""]).join(","));
  const [days, setDays] = useState<number[]>((cfg.weekdays as number[]) || []);
  return (
    <div className="space-y-3 text-sm">
      <label className="block text-xs text-muted">保存图片的 wxid，一行一个</label>
      <textarea value={wxids} onChange={(e) => setWxids(e.target.value)} rows={3} className="w-full rounded-lg border border-line px-3 py-2" />
      <div className="grid gap-3 md:grid-cols-2">
        <label className="text-xs text-muted">图片时间（开始,结束）<input value={img} onChange={(e) => setImg(e.target.value)} className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-sm" /></label>
        <label className="text-xs text-muted">文字时间（开始,结束）<input value={text} onChange={(e) => setText(e.target.value)} className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-sm" /></label>
      </div>
      <div className="flex flex-wrap gap-2">
        {DAYS.map((label, index) => {
          const value = index === 6 ? 6 : index;
          const on = days.includes(value);
          return (
            <button key={label} type="button" className={`rounded-full border px-3 py-1 text-xs ${on ? "border-pine bg-moss text-pine" : "border-line"}`} onClick={() => setDays((prev) => on ? prev.filter((d) => d !== value) : [...prev, value])}>{label}</button>
          );
        })}
      </div>
      <button className="rounded-lg bg-pine px-3 py-2 text-sm text-white" onClick={() => onSave(item.id, enabled, {
        saveimg_wxids: wxids.split(/\n/).map((s) => s.trim()).filter(Boolean),
        img_time_range: img.split(",").map((s) => s.trim()).filter(Boolean),
        text_time_range: text.split(",").map((s) => s.trim()).filter(Boolean),
        weekdays: days,
      })}>保存配置</button>
    </div>
  );
}
