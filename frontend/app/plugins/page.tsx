"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { PluginItem } from "@/lib/types";
import { Body, Empty, Page, Switch, btnPrimary, inputCls } from "@/components/ui";

const DAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];

type Save = (id: string, enabled: boolean, config: Record<string, unknown>) => Promise<void>;

export default function PluginsPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["plugins"], queryFn: () => api<PluginItem[]>("/admin/api/plugins") });

  async function save(id: string, enabled: boolean, config: Record<string, unknown>) {
    try {
      await api("/admin/api/plugins/" + id, { method: "PUT", body: JSON.stringify({ enabled, config }) });
      toast.success("已保存");
      client.invalidateQueries({ queryKey: ["plugins"] });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "保存失败");
    }
  }

  return (
    <Page title="插件" backHref="/discover/">
      <Body>
        <p className="px-4 pt-3 text-xs text-muted md:px-0">猜成语和抢红包按当前登录位置保存，扫码成功后归到对应微信号。关闭接收消息后，插件仍会处理回调。</p>
        {(query.data || []).map((item) => (
          <PluginCard key={item.id} item={item} onSave={save} />
        ))}
        {!query.data?.length && <Empty>{query.isLoading ? "加载中…" : "没有插件"}</Empty>}
      </Body>
    </Page>
  );
}

function PluginCard({ item, onSave }: { item: PluginItem; onSave: Save }) {
  const [enabled, setEnabled] = useState(item.enabled);
  return (
    <section className="mt-2 bg-card md:mt-4 md:rounded-lg md:border md:border-line">
      <div className="flex items-center gap-3 border-b border-line px-4 py-3">
        <h2 className="text-[16px] font-medium">{item.name}</h2>
        <span className={`rounded px-1.5 py-0.5 text-xs ${enabled ? "bg-moss text-pine" : "bg-[#f2f2f2] text-muted"}`}>{enabled ? "运行中" : "已停止"}</span>
        <span className="ml-auto">
          <Switch
            checked={enabled}
            onChange={(next) => {
              setEnabled(next);
              void onSave(item.id, next, item.config);
            }}
          />
        </span>
      </div>
      <div className="p-4">
        {item.id === "qhb" ? <QhbForm item={item} enabled={enabled} onSave={onSave} /> : <CcyForm item={item} enabled={enabled} onSave={onSave} />}
      </div>
    </section>
  );
}

function QhbForm({ item, enabled, onSave }: { item: PluginItem; enabled: boolean; onSave: Save }) {
  const initial = ((item.config.blacklist as string[]) || []).join("\n");
  const [text, setText] = useState(initial);
  const tags = text.split(/\n|,/).map((s) => s.trim()).filter(Boolean);
  return (
    <div>
      <p className="mb-2 text-xs text-muted">群名包含这些文字时不抢，一行一个。</p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={4} className={inputCls} />
      <div className="mt-2 flex flex-wrap gap-2">
        {tags.map((tag) => (
          <span key={tag} className="rounded bg-[#f2f2f2] px-2 py-0.5 text-xs">{tag}</span>
        ))}
      </div>
      <button className={`${btnPrimary} mt-3`} onClick={() => onSave(item.id, enabled, { blacklist: tags })}>保存配置</button>
    </div>
  );
}

function CcyForm({ item, enabled, onSave }: { item: PluginItem; enabled: boolean; onSave: Save }) {
  const cfg = item.config;
  const [wxids, setWxids] = useState(((cfg.saveimg_wxids as string[]) || []).join("\n"));
  const [img, setImg] = useState(((cfg.img_time_range as string[]) || ["", ""]).join(","));
  const [text, setText] = useState(((cfg.text_time_range as string[]) || ["", ""]).join(","));
  const [days, setDays] = useState<number[]>((cfg.weekdays as number[]) || []);
  return (
    <div className="space-y-3 text-sm">
      <label className="block text-xs text-muted">保存图片的 wxid，一行一个</label>
      <textarea value={wxids} onChange={(e) => setWxids(e.target.value)} rows={3} className={inputCls} />
      <div className="grid gap-3 md:grid-cols-2">
        <label className="text-xs text-muted">
          图片时间（开始,结束）
          <input value={img} onChange={(e) => setImg(e.target.value)} className={`${inputCls} mt-1`} />
        </label>
        <label className="text-xs text-muted">
          文字时间（开始,结束）
          <input value={text} onChange={(e) => setText(e.target.value)} className={`${inputCls} mt-1`} />
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        {DAYS.map((label, index) => {
          const value = index === 6 ? 6 : index;
          const on = days.includes(value);
          return (
            <button
              key={label}
              type="button"
              className={`rounded-full border px-3 py-1 text-xs ${on ? "border-pine bg-moss text-pine" : "border-line"}`}
              onClick={() => setDays((prev) => (on ? prev.filter((d) => d !== value) : [...prev, value]))}
            >
              {label}
            </button>
          );
        })}
      </div>
      <button
        className={btnPrimary}
        onClick={() =>
          onSave(item.id, enabled, {
            saveimg_wxids: wxids.split(/\n/).map((s) => s.trim()).filter(Boolean),
            img_time_range: img.split(",").map((s) => s.trim()).filter(Boolean),
            text_time_range: text.split(",").map((s) => s.trim()).filter(Boolean),
            weekdays: days,
          })
        }
      >
        保存配置
      </button>
    </div>
  );
}
