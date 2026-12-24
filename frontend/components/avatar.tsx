"use client";

import { useEffect, useState } from "react";
import { withAccount } from "@/lib/api";

const CACHE_NAME = "wegram-avatars-v1";
const memory = new Map<string, string>();
const pending = new Map<string, Promise<string>>();

function hue(seed: string) {
  let h = 0;
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) >>> 0;
  return h % 360;
}

function initial(label: string) {
  const text = (label || "?").trim();
  return text.slice(0, 1).toUpperCase() || "?";
}

async function resolveCached(src: string): Promise<string> {
  if (!src) return "";
  if (src.startsWith("blob:") || src.startsWith("data:")) return src;
  src = withAccount(src);
  const hit = memory.get(src);
  if (hit) return hit;
  const wait = pending.get(src);
  if (wait) return wait;

  const job = (async () => {
    try {
      if (typeof caches !== "undefined") {
        const cache = await caches.open(CACHE_NAME);
        let res = await cache.match(src);
        if (!res) {
          res = await fetch(src, { credentials: "same-origin", cache: "force-cache" });
          if (res.ok) {
            try {
              await cache.put(src, res.clone());
            } catch {
              /* ignore quota / opaque */
            }
          }
        }
        if (res && res.ok) {
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          memory.set(src, url);
          return url;
        }
      } else {
        const res = await fetch(src, { credentials: "same-origin", cache: "force-cache" });
        if (res.ok) {
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          memory.set(src, url);
          return url;
        }
      }
    } catch {
      /* fall through */
    }
    memory.set(src, src);
    return src;
  })();

  pending.set(src, job);
  try {
    return await job;
  } finally {
    pending.delete(src);
  }
}

export function Avatar({
  src,
  label,
  size = 36,
  className = "",
}: {
  src?: string;
  label?: string;
  size?: number;
  className?: string;
}) {
  const scoped = src ? withAccount(src) : "";
  const [url, setUrl] = useState(() => (scoped ? memory.get(scoped) || "" : ""));
  const [broken, setBroken] = useState(false);

  useEffect(() => {
    let alive = true;
    setBroken(false);
    if (!src) {
      setUrl("");
      return;
    }
    const key = withAccount(src);
    const cached = memory.get(key);
    if (cached) {
      setUrl(cached);
      return;
    }
    resolveCached(src).then((next) => {
      if (alive) setUrl(next);
    });
    return () => {
      alive = false;
    };
  }, [src]);

  const showImg = !!url && !broken;
  const bg = `hsl(${hue(label || src || "x")} 38% 52%)`;

  return (
    <span
      className={`relative inline-grid shrink-0 place-items-center overflow-hidden text-white ${className}`}
      style={{
        width: size,
        height: size,
        borderRadius: Math.max(4, Math.round(size * 0.12)),
        background: showImg ? "#e5e5e5" : bg,
        fontSize: Math.max(11, size * 0.4),
      }}
      aria-hidden
    >
      {showImg ? (
        <img
          src={url}
          alt=""
          className="h-full w-full object-cover"
          onError={() => setBroken(true)}
          decoding="async"
        />
      ) : (
        initial(label || "")
      )}
    </span>
  );
}
