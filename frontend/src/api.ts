import type { StreamEvent } from "./types";

export const OFFLINE_MESSAGE = "暂时无法连接本地服务，请确认研途服务已启动后重试。";
const USER_KEY = "yantu.user_id";

export function getActiveUserId(): string {
  try {
    return window.localStorage.getItem(USER_KEY) || "u_demo";
  } catch {
    return "u_demo";
  }
}

export function setActiveUserId(userId: string): void {
  try {
    window.localStorage.setItem(USER_KEY, userId || "u_demo");
  } catch {
    /* 忽略存储不可用 */
  }
}

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function authHeaders(extra?: Record<string, string>): Record<string, string> {
  return {
    "X-Kaoyan-User": getActiveUserId(),
    ...(extra ?? {}),
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    const headers = authHeaders(init?.headers as Record<string, string> | undefined);
    res = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError(0, OFFLINE_MESSAGE, null);
  }
  if (!res.ok) {
    let detail: unknown = null;
    try {
      detail = await res.json();
    } catch {
      detail = null;
    }
    throw new ApiError(res.status, `请求未成功（${res.status}）`, detail);
  }
  return (await res.json()) as T;
}

export const api = {
  get<T>(path: string): Promise<T> {
    return request<T>(path, { headers: { Accept: "application/json" } });
  },
  post<T>(path: string, body: unknown = {}): Promise<T> {
    return request<T>(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
  },
  patch<T>(path: string, body: unknown = {}): Promise<T> {
    return request<T>(path, {
      method: "PATCH",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
  },
  put<T>(path: string, body: unknown = {}): Promise<T> {
    return request<T>(path, {
      method: "PUT",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
  },
  del<T>(path: string): Promise<T> {
    return request<T>(path, { method: "DELETE", headers: { Accept: "application/json" } });
  },
  async upload<T>(path: string, formData: FormData): Promise<T> {
    let res: Response;
    try {
      res = await fetch(path, {
        method: "POST",
        headers: authHeaders({ Accept: "application/json" }),
        body: formData,
      });
    } catch {
      throw new ApiError(0, OFFLINE_MESSAGE, null);
    }
    if (!res.ok) {
      throw new ApiError(res.status, `上传失败（${res.status}）`, null);
    }
    return (await res.json()) as T;
  },
};

export function exportDownloadUrl(path: string): string {
  const sep = path.includes("?") ? "&" : "?";
  return `${path}${sep}user_id=${encodeURIComponent(getActiveUserId())}`;
}

export async function streamAgentTurn(
  payload: Record<string, unknown>,
  onEvent: (ev: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch("/api/agent/stream", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json", Accept: "text/event-stream" }),
      body: JSON.stringify({ user_id: getActiveUserId(), ...payload }),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") return;
    throw new Error(OFFLINE_MESSAGE);
  }
  if (!res.ok || !res.body) {
    throw new Error("AI 导师暂时没有给出回应，请稍后再试。");
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let finished = false;

  const consume = (chunk: string) => {
    const dataLine = chunk.split("\n").find((line) => line.startsWith("data: "));
    if (!dataLine) return;
    try {
      const parsed = JSON.parse(dataLine.slice(6)) as StreamEvent;
      if (parsed.type === "done") finished = true;
      onEvent(parsed);
    } catch {
      /* 忽略非 JSON 行 */
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    for (const part of parts) consume(part);
  }
  if (buffer.trim()) consume(buffer);
  if (!finished) {
    onEvent({
      type: "done",
      data: { status: "ok" },
    });
  }
}
