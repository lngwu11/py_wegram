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

function isStickerMessage(item: MessageItem) {
  const mt = String(item.msg_type || "");
  return mt === "47" || mt === "8";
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
  const local = item.msg_id ? withAccount(`/admin/media/image/${item.msg_id}`) : "";
  const media = item.mediaUrl ? withAccount(item.mediaUrl) : "";
  return (
    <PreviewImage
      src={local || media}
      fallbackSrc={local && media && local !== media ? media : ""}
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

function HongbaoCard({ rich }: { rich: MessageRich }) {
  const title = rich.title || "恭喜发财，大吉大利";
  const status = rich.desc || "领取红包";
  return (
    <div className="w-[240px] max-w-full overflow-hidden rounded-md bg-[#f6a54d] text-left text-white md:w-[260px]">
      <div className="flex items-center gap-3 px-3 py-3">
        <img src="/hongbao-icon.svg" alt="" width={44} height={44} className="h-11 w-11 shrink-0" draggable={false} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[16px] leading-snug">{title}</span>
          <span className="mt-0.5 block text-[12px] leading-snug text-white/90">{status}</span>
        </span>
      </div>
      <div className="border-t border-white/25 px-3 py-1.5 text-[11px] text-white/85">微信红包</div>
    </div>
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
  const text = item.text || "";
  const builtinEmoji = !!text && emojiOnly(text);

  if (!photo && (isStickerMessage(item) || (rich?.kind === "emoji" && !builtinEmoji))) {
    return <EmojiBody rich={rich || { kind: "emoji", text, desc: text }} fallback={text} msgId={item.msg_id} />;
  }
  if (rich?.kind === "hongbao" || text.startsWith("[微信红包]")) {
    return (
      <HongbaoCard
        rich={
          rich?.kind === "hongbao"
            ? rich
            : {
                kind: "hongbao",
                title: text.replace(/^\[微信红包\]\s*/, "") || "恭喜发财，大吉大利",
                desc: "领取红包",
              }
        }
      />
    );
  }
  if (rich?.kind === "link") return <LinkCard rich={rich} />;
  if (rich?.kind === "quote") return <QuoteBody rich={rich} mine={mine} />;

  const isImage =
    photo ||
    (!!item.mediaUrl &&
      (/\.(png|jpg|jpeg|gif|webp)(\?|$)/i.test(item.mediaUrl) || item.mediaUrl.includes("/chat_images/")));
  const plainEmoji = builtinEmoji && !item.mediaUrl && !photo;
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
