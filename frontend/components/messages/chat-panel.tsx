"use client";

import { FormEvent, KeyboardEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { toast } from "sonner";
import { Smile } from "lucide-react";
import { Avatar } from "@/components/avatar";
import { EmojiPicker } from "@/components/emoji-picker";
import { MessageBody, SystemNotice, isSystemNotice } from "@/components/message-body";
import { PageHeader } from "@/components/ui";
import { chatTime, isMobileNow, useIsMobile } from "@/lib/nav";
import type { MessageItem } from "@/lib/types";

const TIME_GAP = 5 * 60;

type Props = {
  title: string;
  isGroup: boolean;
  readOnly: boolean;
  items: MessageItem[];
  hasMore: boolean;
  selfWxid: string;
  selfAvatar: string;
  backBadge: number;
  onBack: () => void;
  onLoadOlder: () => Promise<void>;
  onSend: (text: string) => Promise<void>;
};

export function ChatPanel({ title, isGroup, readOnly, items, hasMore, selfWxid, selfAvatar, backBadge, onBack, onLoadOlder, onSend }: Props) {
  const mobile = useIsMobile();
  const parentRef = useRef<HTMLDivElement>(null);
  const stickBottom = useRef(true);
  const loading = useRef(false);
  const anchor = useRef<{ height: number; top: number } | null>(null);
  const [loadingOlder, setLoadingOlder] = useState(false);

  const virtual = useVirtualizer({
    count: items.length,
    getScrollElement: () => parentRef.current,
    getItemKey: (index) => items[index]?.msg_id ?? index,
    estimateSize: () => 72,
    overscan: 8,
  });
  const totalSize = virtual.getTotalSize();

  useLayoutEffect(() => {
    const saved = anchor.current;
    const el = parentRef.current;
    if (!saved || !el) return;
    anchor.current = null;
    el.scrollTop = saved.top + (virtual.getTotalSize() - saved.height);
  }, [items.length, virtual]);

  useEffect(() => {
    if (!items.length || !stickBottom.current) return;
    requestAnimationFrame(() => virtual.scrollToIndex(items.length - 1, { align: "end" }));
  }, [items.length, totalSize, virtual]);

  async function maybeLoadOlder() {
    const el = parentRef.current;
    if (!el || !hasMore || loading.current || el.scrollTop > 80) return;
    loading.current = true;
    setLoadingOlder(true);
    anchor.current = { height: virtual.getTotalSize(), top: el.scrollTop };
    try {
      await onLoadOlder();
    } catch {
      anchor.current = null;
    } finally {
      loading.current = false;
      setLoadingOlder(false);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader
        title={title}
        onBack={onBack}
        backMobileOnly
        backLabel={backBadge > 0 ? (backBadge > 99 ? "99+" : backBadge) : undefined}
        className="md:bg-chat"
      />
      <div
        ref={parentRef}
        className="relative min-h-0 flex-1 overflow-auto overscroll-contain"
        onScroll={() => {
          const el = parentRef.current;
          if (!el) return;
          stickBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
          void maybeLoadOlder();
        }}
      >
        {(hasMore || loadingOlder) && (
          <div className="pointer-events-none absolute inset-x-0 top-1 z-10 text-center text-xs text-[#b2b2b2]">
            {loadingOlder ? "加载中…" : "上滑查看更早消息"}
          </div>
        )}
        <div style={{ height: totalSize, position: "relative" }}>
          {virtual.getVirtualItems().map((row) => {
            const item = items[row.index];
            const prev = items[row.index - 1];
            const showTime = !prev || (item.create_time || 0) - (prev.create_time || 0) > TIME_GAP;
            const mine = !!selfWxid && (item.sender_wxid === selfWxid || item.from_wxid === selfWxid);
            const avatarSrc = mine && selfAvatar ? item.avatar || selfAvatar : item.avatar;
            const name = item.sender_name || item.sender_wxid || "?";
            const system = isSystemNotice(item);
            return (
              <article
                key={row.key}
                ref={virtual.measureElement}
                data-index={row.index}
                className={`absolute left-0 top-0 w-full px-3 md:px-6 ${system ? "pb-2" : "pb-3"}`}
                style={{ transform: `translateY(${row.start}px)` }}
              >
                {showTime ? (
                  <div className="pb-3 pt-4 text-center text-xs text-[#b2b2b2]">{chatTime(item.create_time)}</div>
                ) : (
                  <div className="h-1" />
                )}
                {system ? (
                  <SystemNotice item={item} />
                ) : (
                  <div className={`flex gap-2.5 ${mine ? "flex-row-reverse" : ""}`}>
                    <Avatar src={avatarSrc} label={mine ? "我" : name} size={mobile ? 40 : 36} />
                    <div className={`flex min-w-0 max-w-[72%] flex-col md:max-w-[60%] ${mine ? "items-end" : "items-start"}`}>
                      {isGroup && !mine && <div className="mb-1 max-w-full truncate text-xs text-[#9b9b9b]">{name}</div>}
                      <MessageBody item={item} mine={mine} />
                    </div>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      </div>
      {!readOnly && (
        <Composer
          onSend={async (text) => {
            stickBottom.current = true;
            await onSend(text);
          }}
          onFocus={() => {
            if (!stickBottom.current || !items.length) return;
            setTimeout(() => virtual.scrollToIndex(items.length - 1, { align: "end" }), 250);
          }}
        />
      )}
    </div>
  );
}

function Composer({ onSend, onFocus }: { onSend: (text: string) => Promise<void>; onFocus: () => void }) {
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [picker, setPicker] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);
  const ready = !!draft.trim();

  function autosize() {
    const el = ref.current;
    if (!el) return;
    if (!isMobileNow()) {
      el.style.height = "";
      return;
    }
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 120) + "px";
  }

  function insertEmoji(token: string) {
    const el = ref.current;
    const start = el?.selectionStart ?? draft.length;
    const end = el?.selectionEnd ?? draft.length;
    const next = draft.slice(0, start) + token + draft.slice(end);
    setDraft(next);
    requestAnimationFrame(() => {
      const box = ref.current;
      if (!box) return;
      const caret = start + token.length;
      if (!picker) box.focus();
      box.setSelectionRange(caret, caret);
      autosize();
    });
  }

  async function submit() {
    const text = draft.trim();
    if (!text || sending) return;
    setSending(true);
    try {
      await onSend(text);
      setDraft("");
      setPicker(false);
      requestAnimationFrame(autosize);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "发送失败");
    } finally {
      setSending(false);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    void submit();
  }

  return (
    <form
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        void submit();
      }}
      className="pb-safe shrink-0 border-t border-line bg-bar md:bg-chat"
    >
      <div className="hidden items-center px-4 pt-2 md:flex">
        <button
          type="button"
          aria-label="表情"
          title="表情"
          onClick={() => setPicker((v) => !v)}
          className={`grid h-8 w-8 place-items-center rounded-md ${picker ? "bg-[#e6e6e6] text-ink" : "text-[#7d7d7d] hover:bg-[#e6e6e6]"}`}
        >
          <Smile size={22} strokeWidth={1.6} />
        </button>
      </div>
      {picker && (
        <div className="hidden md:block">
          <EmojiPicker onPick={insertEmoji} />
        </div>
      )}
      <div className="flex items-end gap-2 px-2 py-2 md:block md:p-0">
        <textarea
          ref={ref}
          rows={1}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            autosize();
          }}
          onKeyDown={onKeyDown}
          onFocus={() => {
            setPicker(false);
            onFocus();
          }}
          enterKeyHint="send"
          placeholder={isMobileNow() ? "" : "Enter 发送，Shift+Enter 换行"}
          className="block max-h-[120px] min-h-[38px] min-w-0 flex-1 resize-none rounded-md bg-white px-3 py-2 text-[16px] leading-[22px] outline-none md:h-32 md:max-h-none md:w-full md:rounded-none md:bg-transparent md:px-6 md:py-3 md:text-[14px] md:placeholder:text-[#c2c2c2]"
        />
        <button
          type="button"
          aria-label="表情"
          onClick={() => setPicker((v) => !v)}
          className={`grid h-[38px] w-9 shrink-0 place-items-center md:hidden ${picker ? "text-pine" : "text-[#4c4c4c]"}`}
        >
          <Smile size={26} strokeWidth={1.6} />
        </button>
        <div className={`${ready ? "" : "hidden"} md:flex md:justify-end md:px-6 md:pb-4`}>
          <button
            type="submit"
            disabled={sending || !ready}
            className="h-[38px] shrink-0 rounded-md bg-pine px-3.5 text-[15px] text-white md:h-8 md:bg-[#e9e9e9] md:px-7 md:text-sm md:text-pine md:hover:bg-[#d2d2d2] md:disabled:text-[#b2b2b2]"
          >
            {sending ? "发送中" : "发送"}
          </button>
        </div>
      </div>
      {picker && (
        <div className="md:hidden">
          <EmojiPicker onPick={insertEmoji} />
        </div>
      )}
    </form>
  );
}
