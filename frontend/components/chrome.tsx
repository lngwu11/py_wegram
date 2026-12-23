"use client";

import { createContext, useContext, useEffect } from "react";

type Chrome = { setHideTabs: (hide: boolean) => void };

export const ChromeContext = createContext<Chrome>({ setHideTabs: () => {} });

/** 移动端进入二级页（聊天窗口、详情）时隐藏底部标签栏 */
export function useHideTabs(hide: boolean) {
  const { setHideTabs } = useContext(ChromeContext);
  useEffect(() => {
    setHideTabs(hide);
    return () => setHideTabs(false);
  }, [hide, setHideTabs]);
}
