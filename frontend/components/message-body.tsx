"use client";

import { useState } from "react";
import type { MessageItem, MessageRich } from "@/lib/types";

function EmojiBody({ rich, fallback }: { rich: MessageRich; fallback: string }) {
  const src = rich.mediaUrl || rich.url || "";
  const [broken, setBroken] = useState(false);
  if (!src || broken) {
    return (
      <span className="inline-flex items-center rounded-xl bg-[#f7f1e6] px-3 py-2 text-2xl leading-none">
        {rich.desc || rich.text || fallback || "表情"}
      </span>
    );
  }
  return (
    <img
      src={src}
      alt={rich.desc || rich.text || "表情"}
      className="max-h-36 max-w-[9rem] rounded-lg object-contain"
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setBroken(true)}
    />
  );
}

function LinkCard({ rich, mine }: { rich: MessageRich; mine: boolean }) {
  const href = rich.url || "#";
  const title = rich.title || "链接";
  const desc = rich.desc || "";
  const thumb = rich.thumb || "";
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={`block max-w-full overflow-hidden rounded-xl border border-line text-left no-underline transition hover:border-pine/40 ${
        mine ? "bg-moss/70" : "bg-white"
      }`}
    >
      {thumb ? (
        <img
          src={thumb}
          alt=""
          className="h-28 w-full object-cover"
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={(e) => {
            (e.currentTarget as HTMLImageElement).style.display = "none";
          }}
        />
      ) : null}
      <span className="block space-y-1 px-3 py-2.5">
        <span className="line-clamp-2 text-sm font-medium text-ink">{title}</span>
        {desc ? <span className="line-clamp-2 text-xs text-muted">{desc}</span> : null}
        {rich.url ? (
          <span className="block truncate text-[11px] text-pine/80">{rich.url.replace(/^https?:\/\//, "")}</span>
        ) : null}
      </span>
    </a>
  );
}

function QuoteBody({ rich, mine }: { rich: MessageRich; mine: boolean }) {
  const reply = (rich.text || "").trim();
  const author = (rich.author || "").trim();
  const ref = (rich.ref || "").trim();
  return (
    <div className={`inline-block max-w-full rounded-xl px-3 py-2 text-left text-sm ${mine ? "bg-moss" : "bg-[#f2ebe0]"}`}>
      {(author || ref) && (
        <div className="mb-1.5 rounded-md border-l-2 border-pine/50 bg-black/[0.04] px-2 py-1.5 text-xs text-muted">
          {author ? <div className="mb-0.5 font-medium text-ink/70">{author}</div> : null}
          <div className="line-clamp-4 whitespace-pre-wrap break-words">{ref || "…"}</div>
        </div>
      )}
      {reply ? <div className="whitespace-pre-wrap break-words">{reply}</div> : null}
    </div>
  );
}

export function MessageBody({ item, mine }: { item: MessageItem; mine: boolean }) {
  const rich = item.rich;
  const bubble = mine ? "bg-moss" : "bg-[#f2ebe0]";

  if (rich?.kind === "emoji") {
    return <EmojiBody rich={rich} fallback={item.text} />;
  }
  if (rich?.kind === "link") {
    return <LinkCard rich={rich} mine={mine} />;
  }
  if (rich?.kind === "quote") {
    return <QuoteBody rich={rich} mine={mine} />;
  }

  return (
    <>
      {item.text ? (
        <p className={`mt-0 inline-block rounded-xl px-3 py-2 text-left text-sm whitespace-pre-wrap ${bubble}`}>
          {item.text}
        </p>
      ) : null}
      {item.mediaUrl &&
        (/\.(png|jpg|jpeg|gif|webp)$/i.test(item.mediaUrl) ? (
          <a href={item.mediaUrl} target="_blank" rel="noreferrer" className="mt-2 inline-block">
            <img alt="" src={item.mediaUrl} className="max-h-48 rounded-lg" />
          </a>
        ) : (
          <a className="mt-1 inline-block text-sm text-pine" href={item.mediaUrl} target="_blank" rel="noreferrer">
            打开文件
          </a>
        ))}
    </>
  );
}
