"use client";

import { FormEvent, useState } from "react";
import { ApiError } from "@/lib/api";

export default function LoginPage() {
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setPending(true);
    setMessage("");
    try {
      const response = await fetch("/admin/api/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: String(form.get("username") || "").trim(),
          password: String(form.get("password") || ""),
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new ApiError(response.status, data.message || "登录失败");
      location.assign("/");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "登录失败");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="grid min-h-dvh place-items-center px-4">
      <form onSubmit={onSubmit} className="w-full max-w-sm rounded-2xl border border-line bg-card p-6 shadow-[0_16px_40px_rgba(23,33,28,0.06)]">
        <div className="mb-6 flex items-center gap-3">
          <span className="grid h-10 w-10 place-items-center rounded-lg bg-pine text-white">W</span>
          <div>
            <h1 className="font-[family-name:var(--font-source)] text-2xl">Wegram</h1>
            <p className="text-sm text-muted">登录后进入管理台</p>
          </div>
        </div>
        <label className="mb-1 block text-xs text-muted">账号</label>
        <input name="username" autoComplete="username" required className="mb-3 w-full rounded-lg border border-line bg-white px-3 py-2" />
        <label className="mb-1 block text-xs text-muted">密码</label>
        <input name="password" type="password" autoComplete="current-password" required className="mb-3 w-full rounded-lg border border-line bg-white px-3 py-2" />
        {message && <p className="mb-3 text-sm text-clay">{message}</p>}
        <button disabled={pending} className="w-full rounded-lg bg-pine py-2.5 text-white">{pending ? "登录中" : "登录"}</button>
      </form>
    </div>
  );
}
