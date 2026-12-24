"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { goBack } from "@/lib/nav";

export function Badge({ count, dot = false, className = "" }: { count: number; dot?: boolean; className?: string }) {
  if (count <= 0) return null;
  if (dot) return <span className={`inline-block h-2.5 w-2.5 rounded-full bg-clay ${className}`} />;
  return (
    <span className={`inline-grid h-[18px] min-w-[18px] place-items-center rounded-full bg-clay px-1 text-[11px] leading-none text-white ${className}`}>
      {count > 99 ? "99+" : count}
    </span>
  );
}

type HeaderProps = {
  title: React.ReactNode;
  /** 上级页面地址：仅移动端显示返回键 */
  backHref?: string;
  /** 自定义返回：两端都显示返回键 */
  onBack?: () => void;
  /** onBack 也只在移动端显示 */
  backMobileOnly?: boolean;
  backLabel?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
};

export function PageHeader({ title, backHref, onBack, backMobileOnly, backLabel, actions, className = "" }: HeaderProps) {
  const router = useRouter();
  const showBack = !!onBack || !!backHref;
  const desktopBack = !!onBack && !backMobileOnly;
  return (
    <header className={`relative flex h-12 shrink-0 items-center border-b border-line bg-bar px-1.5 md:h-14 md:px-5 ${className}`}>
      {showBack && (
        <button
          type="button"
          aria-label="返回"
          onClick={() => (onBack ? onBack() : goBack(router, backHref!))}
          className={`relative z-10 flex h-10 items-center pr-2 text-ink ${desktopBack ? "md:-ml-2 md:mr-1" : "md:hidden"}`}
        >
          <ChevronLeft size={24} strokeWidth={1.8} />
          {backLabel ? <span className="text-[15px]">{backLabel}</span> : null}
        </button>
      )}
      <h1 className="pointer-events-none absolute inset-x-16 truncate text-center text-[16px] font-medium md:pointer-events-auto md:static md:inset-auto md:min-w-0 md:flex-1 md:text-left md:text-[17px]">
        {title}
      </h1>
      <div className="relative z-10 ml-auto flex items-center gap-1 md:ml-3">{actions}</div>
    </header>
  );
}

export function Page({
  children,
  bodyClass = "",
  ...header
}: HeaderProps & { children: React.ReactNode; bodyClass?: string }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader {...header} />
      <div className={`min-h-0 flex-1 overflow-auto ${bodyClass}`}>{children}</div>
    </div>
  );
}

/** 各页卡片统一宽度：PC 居中，移动端贴边 */
export const pageWidthCls = "mx-auto w-full max-w-5xl";

/** 页面内容容器：PC 居中限宽，移动端贴边 */
export function Body({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={`${pageWidthCls} pb-6 md:px-6 md:py-5 ${className}`}>{children}</div>;
}

export function CellGroup({ title, children, className = "" }: { title?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={`mt-2 md:mt-4 ${className}`}>
      {title && <h2 className="px-4 pb-1.5 pt-2 text-[13px] text-muted md:px-1">{title}</h2>}
      <div className="divide-y divide-line overflow-hidden bg-card md:rounded-lg md:border md:border-line">{children}</div>
    </section>
  );
}

type CellProps = {
  icon?: React.ReactNode;
  label: React.ReactNode;
  desc?: React.ReactNode;
  value?: React.ReactNode;
  href?: string;
  onClick?: () => void;
  chevron?: boolean;
  danger?: boolean;
  className?: string;
};

export function Cell({ icon, label, desc, value, href, onClick, chevron, danger, className = "" }: CellProps) {
  const arrow = chevron ?? (!!href || !!onClick);
  const inner = (
    <>
      {icon && <span className="shrink-0">{icon}</span>}
      <span className="min-w-0 flex-1">
        <span className={`block truncate text-[16px] ${danger ? "text-clay" : ""}`}>{label}</span>
        {desc && <span className="mt-0.5 block truncate text-[13px] text-muted">{desc}</span>}
      </span>
      {value !== undefined && <span className="max-w-[55%] shrink-0 truncate text-right text-[15px] text-muted">{value}</span>}
      {arrow && <ChevronRight size={18} className="shrink-0 text-[#b2b2b2]" />}
    </>
  );
  const cls = `flex min-h-[52px] w-full items-center gap-3 px-4 py-2.5 text-left active:bg-pick md:hover:bg-[#f5f5f5] ${className}`;
  if (href) return <Link href={href} className={cls}>{inner}</Link>;
  if (onClick) return <button type="button" onClick={onClick} className={cls}>{inner}</button>;
  return <div className={cls}>{inner}</div>;
}

export function IconTile({ bg, children }: { bg: string; children: React.ReactNode }) {
  return (
    <span className="grid h-8 w-8 place-items-center rounded-md text-white" style={{ background: bg }}>
      {children}
    </span>
  );
}

export function Switch({ checked, onChange, disabled }: { checked: boolean; onChange: (next: boolean) => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative h-[30px] w-[50px] shrink-0 rounded-full transition-colors ${checked ? "bg-pine" : "bg-[#e5e5e5]"}`}
    >
      <span className={`absolute top-[2px] h-[26px] w-[26px] rounded-full bg-white shadow transition-all ${checked ? "left-[22px]" : "left-[2px]"}`} />
    </button>
  );
}

export function SearchBox({ value, onChange, placeholder = "搜索", className = "" }: { value: string; onChange: (v: string) => void; placeholder?: string; className?: string }) {
  return (
    <input
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      type="search"
      className={`h-8 w-full rounded-md bg-white px-3 text-center text-sm outline-none placeholder:text-[#b2b2b2] focus:text-left md:bg-[#e2e2e2] md:text-left ${className}`}
    />
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <p className="px-4 py-10 text-center text-sm text-muted">{children}</p>;
}

/** 移动端底部弹层，PC 端居中对话框 */
export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title?: React.ReactNode; children: React.ReactNode }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end bg-black/40 md:items-center md:justify-center" onClick={onClose}>
      <div
        className="pb-safe max-h-[85dvh] w-full overflow-auto rounded-t-xl bg-card md:max-w-md md:rounded-xl"
        onClick={(e) => e.stopPropagation()}
      >
        {title && <div className="border-b border-line px-4 py-3 text-center text-[15px] font-medium">{title}</div>}
        <div className="p-4">{children}</div>
      </div>
    </div>
  );
}

export function Pager({ page, total, size, onChange }: { page: number; total: number; size: number; onChange: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size));
  if (pages <= 1) return <p className="py-4 text-center text-xs text-[#b2b2b2]">共 {total} 项</p>;
  return (
    <div className="flex items-center justify-center gap-4 py-4 text-sm">
      <button disabled={page <= 1} className="text-pine disabled:text-[#b2b2b2]" onClick={() => onChange(page - 1)}>上一页</button>
      <span className="text-xs text-muted">{page} / {pages} · 共 {total}</span>
      <button disabled={page >= pages} className="text-pine disabled:text-[#b2b2b2]" onClick={() => onChange(page + 1)}>下一页</button>
    </div>
  );
}

export function Check({ on }: { on: boolean }) {
  return (
    <span className={`grid h-5 w-5 shrink-0 place-items-center rounded-full border ${on ? "border-pine bg-pine text-white" : "border-[#c7c7c7] bg-white"}`}>
      {on && (
        <svg viewBox="0 0 12 12" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M2.5 6.2 5 8.5l4.5-5" />
        </svg>
      )}
    </span>
  );
}

export const btnPrimary = "rounded-md bg-pine px-4 py-2 text-sm text-white active:opacity-80";
export const btnPlain = "rounded-md bg-[#f2f2f2] px-4 py-2 text-sm text-ink active:bg-pick";
export const inputCls = "w-full rounded-md border border-line bg-white px-3 py-2 text-sm outline-none focus:border-pine";
