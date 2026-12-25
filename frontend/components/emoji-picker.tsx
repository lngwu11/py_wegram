"use client";

import { useEffect, useState } from "react";
import { EMOJI_GROUPS, emojiSrc, emojiToken, readRecent, rememberEmoji } from "@/lib/wechat-emoji";

export function EmojiPicker({ onPick }: { onPick: (token: string) => void }) {
  const [group, setGroup] = useState(EMOJI_GROUPS[0].id);
  const [recent, setRecent] = useState<string[]>([]);
  useEffect(() => setRecent(readRecent()), []);

  const names = group === "recent" ? recent : EMOJI_GROUPS.find((item) => item.id === group)?.names || [];

  function pick(name: string) {
    setRecent(rememberEmoji(name));
    onPick(emojiToken(name));
  }

  return (
    <div className="border-t border-line bg-bar">
      <div className="no-scrollbar flex gap-1 overflow-x-auto px-2 pt-2 text-xs">
        <Tab on={group === "recent"} onClick={() => setGroup("recent")} disabled={!recent.length}>最近</Tab>
        {EMOJI_GROUPS.map((item) => (
          <Tab key={item.id} on={group === item.id} onClick={() => setGroup(item.id)}>{item.label}</Tab>
        ))}
      </div>
      <div className="grid max-h-44 grid-cols-[repeat(auto-fill,minmax(40px,1fr))] gap-0.5 overflow-auto px-1.5 py-1.5 md:max-h-52">
        {names.map((name) => (
          <button
            key={name}
            type="button"
            title={name}
            className="grid aspect-square place-items-center rounded-md active:bg-pick md:hover:bg-[#e6e6e6]"
            onClick={() => pick(name)}
          >
            <img src={emojiSrc(name)} alt={name} width={32} height={32} className="h-8 w-8" draggable={false} />
          </button>
        ))}
        {group === "recent" && !recent.length && (
          <p className="col-span-full py-6 text-center text-xs text-muted">还没有用过表情</p>
        )}
      </div>
    </div>
  );
}

function Tab({
  on,
  disabled,
  onClick,
  children,
}: {
  on: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={`shrink-0 rounded-full px-2.5 py-1 ${on ? "bg-white text-ink" : "text-muted"}`}
    >
      {children}
    </button>
  );
}
