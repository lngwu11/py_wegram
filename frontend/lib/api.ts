export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(url: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(url, { ...options, headers, credentials: "same-origin" });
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
  if (location.port === "3000") return "ws://127.0.0.1:8089/admin/ws/messages";
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  return `${protocol}://${location.host}/admin/ws/messages`;
}
