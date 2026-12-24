"use client";

import { useState } from "react";
import { FileText } from "lucide-react";
import type { MessageItem, MessageRich } from "@/lib/types";
import { withAccount } from "@/lib/api";
import { emojiOnly } from "@/lib/wechat-emoji";
import { ImageViewer } from "@/components/image-viewer";
import { WxText } from "@/components/wx-text";

function isChatPhoto(item: MessageItem) {
  const url = item.mediaUrl || "";
  const text = (item.text || "").trim();
  if (String(item.msg_type || "") === "3") return true;
  if (text === "[图片]") return true;
  if (url.includes("/chat_images/")) return true;
  return false;
}

function PreviewImage({
  src,
  fallbackSrc,
  alt,
  className,
  brokenText,
}: {
  src: string;
  fallbackSrc?: string;
  alt: string;
  className: string;
  brokenText: string;
}) {
  const [current, setCurrent] = useState(src);
  const [broken, setBroken] = useState(!src && !fallbackSrc);
  const [preview, setPreview] = useState(false);

  if (broken || !current) {
    return <span className="inline-block px-1 text-3xl leading-none">{brokenText}</span>;
  }

  return (
    <>
      <button type="button" className="block" onClick={() => setPreview(true)} aria-label="查看大图">
        <img
          src={current}
          alt={alt}
          className={className}
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => {
            if (fallbackSrc && current !== fallbackSrc) {
              setCurrent(fallbackSrc);
              return;
            }
            setBroken(true);
          }}
        />
      </button>
      {preview ? <ImageViewer src={current} alt={alt} onClose={() => setPreview(false)} /> : null}
    </>
  );
}

function EmojiBody({ rich, fallback, msgId }: { rich: MessageRich; fallback: string; msgId: string }) {
  const raw = rich.mediaUrl || rich.url || (msgId ? `/admin/media/sticker/${msgId}` : "");
  const src = raw ? withAccount(raw) : "";
  return (
    <PreviewImage
      src={src}
      alt={rich.desc || rich.text || "表情"}
      className="max-h-32 max-w-[8rem] object-contain"
      brokenText={rich.desc || rich.text || fallback || "表情"}
    />
  );
}

function PhotoBody({ item }: { item: MessageItem }) {
  const src = item.mediaUrl ? withAccount(item.mediaUrl) : "";
  const fallback = item.msg_id ? withAccount(`/admin/media/image/${item.msg_id}`) : "";
  return (
    <PreviewImage
      src={src || fallback}
      fallbackSrc={src && fallback && src !== fallback ? fallback : ""}
      alt="图片"
      className="max-h-52 max-w-[min(60vw,240px)] rounded-md"
      brokenText="[图片]"
    />
  );
}

function LinkCard({ rich }: { rich: MessageRich }) {
  const href = rich.url || "#";
  const title = rich.title || "链接";
  const desc = rich.desc || "";
  const thumb = rich.thumb || "";
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="block w-[240px] max-w-full rounded-md bg-white px-3 pb-2 pt-2.5 text-left no-underline md:w-[280px]"
    >
      <span className="line-clamp-2 text-[15px] leading-snug text-ink">{title}</span>
      <span className="mt-1.5 flex gap-2">
        <span className="line-clamp-3 min-w-0 flex-1 text-xs leading-relaxed text-muted">{desc || (rich.url || "").replace(/^https?:\/\//, "")}</span>
        {thumb ? (
          <img
            src={thumb}
            alt=""
            className="h-11 w-11 shrink-0 rounded object-cover"
            loading="lazy"
            referrerPolicy="no-referrer"
            onError={(e) => {
              (e.currentTarget as HTMLImageElement).style.display = "none";
            }}
          />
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
    <span className={`flex max-w-full flex-col gap-1 ${mine ? "items-end" : "items-start"}`}>
      {reply ? (
        <span className={`bubble ${mine ? "bubble-out" : "bubble-in"}`}>
          <WxText text={reply} />
        </span>
      ) : null}
      {(author || ref) && (
        <span className="line-clamp-3 max-w-full rounded bg-[#e3e3e3] px-2 py-1.5 text-left text-xs text-[#7a7a7a]">
          {author ? `${author}：` : ""}
          {ref ? <WxText text={ref} size={16} /> : "…"}
        </span>
      )}
    </span>
  );
}

export function MessageBody({ item, mine }: { item: MessageItem; mine: boolean }) {
  const rich = item.rich;
  const photo = isChatPhoto(item);

  if (!photo && rich?.kind === "emoji") return <EmojiBody rich={rich} fallback={item.text} msgId={item.msg_id} />;
  if (rich?.kind === "link") return <LinkCard rich={rich} />;
  if (rich?.kind === "quote") return <QuoteBody rich={rich} mine={mine} />;

  const isImage =
    photo ||
    (!!item.mediaUrl &&
      (/\.(png|jpg|jpeg|gif|webp)(\?|$)/i.test(item.mediaUrl) || item.mediaUrl.includes("/chat_images/")));
  const text = item.text || "";
  const plainEmoji = !!text && emojiOnly(text) && !item.mediaUrl && !photo;
  return (
    <span className={`flex max-w-full flex-col gap-1.5 ${mine ? "items-end" : "items-start"}`}>
      {text && !photo ? (
        plainEmoji ? (
          <WxText text={text} size={36} className="px-1" />
        ) : (
          <span className={`bubble ${mine ? "bubble-out" : "bubble-in"}`}>
            <WxText text={text} />
          </span>
        )
      ) : null}
      {isImage ? <PhotoBody item={item} /> : null}
      {!isImage && item.mediaUrl ? (
        <a
          className="flex w-[220px] items-center gap-3 rounded-md bg-white px-3 py-2.5 text-sm text-ink no-underline"
          href={withAccount(item.mediaUrl)}
          target="_blank"
          rel="noreferrer"
        >
          <span className="min-w-0 flex-1 truncate">{item.mediaUrl.split("/").pop() || "文件"}</span>
          <FileText size={30} className="shrink-0 text-[#4a90e2]" strokeWidth={1.4} />
        </a>
      ) : null}
    </span>
  );
}
