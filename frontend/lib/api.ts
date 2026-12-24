export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const ACCOUNT_KEY = "wegram.account";

export function currentAccount() {
  if (typeof window === "undefined") return "";
  return localStorage.getItem(ACCOUNT_KEY) || "";
}

export function setCurrentAccount(accountId: string) {
  if (typeof window === "undefined") return;
  const id = (accountId || "").trim();
  if (id) localStorage.setItem(ACCOUNT_KEY, id);
  else localStorage.removeItem(ACCOUNT_KEY);
  document.cookie = id
    ? `wegram_account=${encodeURIComponent(id)}; path=/; SameSite=Lax`
    : "wegram_account=; path=/; Max-Age=0; SameSite=Lax";
}

export function withAccount(url: string) {
  if (!url || typeof window === "undefined") return url;
  const account = currentAccount();
  if (!account || url.includes("account=")) return url;
  if (!url.startsWith("/admin/")) return url;
  return url + (url.includes("?") ? "&" : "?") + "account=" + encodeURIComponent(account);
}

export async function api<T>(url: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const account = currentAccount();
  if (account && !headers.has("X-Wegram-Account")) {
    headers.set("X-Wegram-Account", account);
  }
  const response = await fetch(withAccount(url), { ...options, headers, credentials: "same-origin" });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) {
    if (typeof location !== "undefined" && !location.pathname.startsWith("/login")) {
      location.assign("/login/");
    }
    throw new ApiError(401, (data as { message?: string }).message || "请先登录");
  }
  if (!response.ok) {
    throw new ApiError(response.status, (data as { message?: string }).message || "请求失败");
  }
  return data as T;
}

export async function logout() {
  await api("/admin/api/logout", { method: "POST" });
  location.assign("/login/");
}

export function wsUrl() {
  if (typeof location === "undefined") return "";
  const account = currentAccount();
  const query = account ? `?account=${encodeURIComponent(account)}` : "";
  if (location.port === "3000") return `ws://127.0.0.1:8089/admin/ws/messages${query}`;
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  return `${protocol}://${location.host}/admin/ws/messages${query}`;
}
