"use client";

import { useCallback, useEffect, useState } from "react";

export const MOBILE_QUERY = "(max-width: 767px)";

export function isMobileNow() {
  return typeof window !== "undefined" && window.matchMedia(MOBILE_QUERY).matches;
}

export function useIsMobile() {
  const [mobile, setMobile] = useState(false);
  useEffect(() => {
    const media = window.matchMedia(MOBILE_QUERY);
    const sync = () => setMobile(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);
  return mobile;
}

let inAppHops = 0;

export function markRouteChange() {
  inAppHops += 1;
}

/** 站内跳转过才走浏览器返回，否则直接回到上级页，避免退出站点 */
export function goBack(router: { back: () => void; replace: (href: string) => void }, fallback: string) {
  if (inAppHops > 1) router.back();
  else router.replace(fallback);
}

type WgState = { wg?: string };

function currentState(): WgState {
  return (typeof window !== "undefined" && (window.history.state as WgState)) || {};
}

/**
 * 列表-详情两级切换：选中项写进 URL 参数。
 * 移动端 pushState，让系统返回键/侧滑回到列表；PC 端 replaceState。
 */
export function useDetailParam(name: string) {
  const [value, setValue] = useState("");

  useEffect(() => {
    const read = () => setValue(new URLSearchParams(window.location.search).get(name) || "");
    read();
    window.addEventListener("popstate", read);
    return () => window.removeEventListener("popstate", read);
  }, [name]);

  const open = useCallback(
    (next: string) => {
      const url = new URL(window.location.href);
      const had = !!url.searchParams.get(name);
      url.searchParams.set(name, next);
      if (isMobileNow() && !had) window.history.pushState({ ...currentState(), wg: name }, "", url);
      else window.history.replaceState(window.history.state, "", url);
      setValue(next);
    },
    [name]
  );

  const close = useCallback(() => {
    if (currentState().wg === name) {
      window.history.back();
      return;
    }
    const url = new URL(window.location.href);
    url.searchParams.delete(name);
    window.history.replaceState(window.history.state, "", url);
    setValue("");
  }, [name]);

  return [value, open, close] as const;
}

const WEEK = ["日", "一", "二", "三", "四", "五", "六"];

function pad(n: number) {
  return String(n).padStart(2, "0");
}

function dayDiff(date: Date, now: Date) {
  const a = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const b = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  return Math.round((b - a) / 86_400_000);
}

/** 会话列表右侧时间：今天 HH:mm / 昨天 / 星期X / 年/月/日 */
export function listTime(ts?: number) {
  if (!ts) return "";
  const date = new Date(ts * 1000);
  const now = new Date();
  const diff = dayDiff(date, now);
  if (diff <= 0) return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
  if (diff === 1) return "昨天";
  if (diff < 7) return "星期" + WEEK[date.getDay()];
  return `${String(date.getFullYear()).slice(2)}/${date.getMonth() + 1}/${date.getDate()}`;
}

/** 聊天窗口里的时间分隔条 */
export function chatTime(ts?: number) {
  if (!ts) return "";
  const date = new Date(ts * 1000);
  const now = new Date();
  const diff = dayDiff(date, now);
  const hm = `${pad(date.getHours())}:${pad(date.getMinutes())}`;
  if (diff <= 0) return hm;
  if (diff === 1) return "昨天 " + hm;
  if (diff < 7) return `星期${WEEK[date.getDay()]} ${hm}`;
  if (date.getFullYear() === now.getFullYear()) return `${date.getMonth() + 1}月${date.getDate()}日 ${hm}`;
  return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日 ${hm}`;
}

export function fullTime(ts?: number) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString();
}
