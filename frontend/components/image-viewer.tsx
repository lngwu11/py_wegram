"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { RotateCcw, X, ZoomIn, ZoomOut } from "lucide-react";

const MIN = 0.5;
const MAX = 8;

function clamp(n: number, min: number, max: number) {
  return Math.min(max, Math.max(min, n));
}

export function ImageViewer({ src, alt = "", onClose }: { src: string; alt?: string; onClose: () => void }) {
  const [scale, setScale] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number; ox: number; oy: number } | null>(null);
  const pinch = useRef<{ dist: number; scale: number } | null>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      if (event.key === "+" || event.key === "=") setScale((n) => clamp(n * 1.2, MIN, MAX));
      if (event.key === "-" || event.key === "_") setScale((n) => clamp(n / 1.2, MIN, MAX));
      if (event.key === "0") {
        setScale(1);
        setOffset({ x: 0, y: 0 });
      }
    };
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  function zoomBy(factor: number) {
    setScale((n) => clamp(n * factor, MIN, MAX));
  }

  function reset() {
    setScale(1);
    setOffset({ x: 0, y: 0 });
  }

  function onWheel(event: React.WheelEvent) {
    event.preventDefault();
    zoomBy(event.deltaY < 0 ? 1.12 : 1 / 1.12);
  }

  function onPointerDown(event: React.PointerEvent) {
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.current.size === 1) {
      drag.current = { x: event.clientX, y: event.clientY, ox: offset.x, oy: offset.y };
    }
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      pinch.current = { dist: Math.hypot(a.x - b.x, a.y - b.y), scale };
      drag.current = null;
    }
  }

  function onPointerMove(event: React.PointerEvent) {
    if (!pointers.current.has(event.pointerId)) return;
    pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.current.size === 2 && pinch.current) {
      const [a, b] = [...pointers.current.values()];
      const dist = Math.hypot(a.x - b.x, a.y - b.y);
      if (pinch.current.dist > 0) setScale(clamp(pinch.current.scale * (dist / pinch.current.dist), MIN, MAX));
      return;
    }
    if (drag.current && scale > 1) {
      setOffset({
        x: drag.current.ox + (event.clientX - drag.current.x),
        y: drag.current.oy + (event.clientY - drag.current.y),
      });
    }
  }

  function onPointerUp(event: React.PointerEvent) {
    pointers.current.delete(event.pointerId);
    if (pointers.current.size < 2) pinch.current = null;
    if (pointers.current.size === 0) drag.current = null;
  }

  if (typeof document === "undefined") return null;

  return createPortal(
    <div
      className="fixed inset-0 z-[80] flex flex-col bg-black/90"
      role="dialog"
      aria-modal="true"
      aria-label="查看图片"
      onClick={onClose}
    >
      <div className="flex items-center justify-end gap-1 px-3 py-2 text-white" onClick={(e) => e.stopPropagation()}>
        <button type="button" aria-label="缩小" className="grid h-9 w-9 place-items-center rounded-md hover:bg-white/10" onClick={() => zoomBy(1 / 1.25)}>
          <ZoomOut size={20} />
        </button>
        <button type="button" aria-label="放大" className="grid h-9 w-9 place-items-center rounded-md hover:bg-white/10" onClick={() => zoomBy(1.25)}>
          <ZoomIn size={20} />
        </button>
        <button type="button" aria-label="还原" className="grid h-9 w-9 place-items-center rounded-md hover:bg-white/10" onClick={reset}>
          <RotateCcw size={18} />
        </button>
        <button type="button" aria-label="关闭" className="grid h-9 w-9 place-items-center rounded-md hover:bg-white/10" onClick={onClose}>
          <X size={20} />
        </button>
      </div>
      <div
        className="relative min-h-0 flex-1 touch-none overflow-hidden"
        onClick={(e) => e.stopPropagation()}
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onDoubleClick={() => {
          if (scale > 1.05) reset();
          else setScale(2.5);
        }}
      >
        <img
          src={src}
          alt={alt}
          draggable={false}
          className="absolute left-1/2 top-1/2 max-h-[86vh] max-w-[92vw] select-none object-contain"
          style={{
            transform: `translate(calc(-50% + ${offset.x}px), calc(-50% + ${offset.y}px)) scale(${scale})`,
            cursor: scale > 1 ? "grab" : "zoom-in",
          }}
        />
      </div>
      <div className="pb-safe px-3 py-2 text-center text-xs text-white/70">滚轮或双指缩放，拖动查看，Esc 关闭</div>
    </div>,
    document.body
  );
}
