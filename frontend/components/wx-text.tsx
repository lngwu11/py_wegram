"use client";

import { splitEmoji } from "@/lib/wechat-emoji";

export function WxText({
  text,
  size = 22,
  className = "",
}: {
  text: string;
  size?: number;
  className?: string;
}) {
  const parts = splitEmoji(text);
  if (!parts.length) return null;
  return (
    <span className={className}>
      {parts.map((part, index) =>
        part.type === "text" ? (
          <span key={index}>{part.value}</span>
        ) : (
          <img
            key={index}
            src={part.src}
            alt={"[" + part.name + "]"}
            title={part.name}
            width={size}
            height={size}
            draggable={false}
            className="mx-px inline-block align-[-0.28em]"
            style={{ width: size, height: size }}
          />
        )
      )}
    </span>
  );
}
