import { BASE_URL, TOKEN_KEY } from "@/api/client";
import { sleep } from "@/lib/utils"

export type TaskEvent = {
  task_id: string;
  tenant_id: string;
  status: string;
  progress: number;
  message: string | null;
}

async function connectOnce(onEvent: (e: TaskEvent) => void, onOpen: () => Promise<void>, signal?: AbortSignal): Promise<void> {
  const token = localStorage.getItem(TOKEN_KEY);
  const res = await fetch(`${BASE_URL}/tasks/events`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    signal
  });
  if (res.status === 401 || res.status === 403) {
    window.dispatchEvent(new Event("auth:expired"))
    throw new Error("auth")
  }
  if (!res.ok || !res.body) throw new Error(`SSE 连接失败: ${res.status}`);
  await onOpen?.();                                     // ← 每次连上都通知（首次 + 每次重连）
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";

  for (; ;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const data = block.split("\n").filter(l => l.startsWith("data:")).map(l => l.slice(5).trim()).join("\n");
      if (!data) continue;
      onEvent(JSON.parse(data) as TaskEvent);
    }
  }

}

export async function subscribeTaskEvents(
  onEvent: (e: TaskEvent) => void,
  onOpen: () => Promise<void>,
  signal?: AbortSignal
): Promise<void> {
  let delay = 1000;
  while (!signal?.aborted) {
    try {
      await connectOnce(onEvent, onOpen, signal)
      delay = 1000                                    // 正常结束 = 连上过 → 重置退避
    } catch (error) {
      if (signal?.aborted) return;
      if ((error as Error).message === 'auth') return;
      console.error("SSE 断开，稍后重连", error)
    }
    await sleep(delay + Math.random() * 200, signal) // 退避 + 抖动
    delay = Math.min(delay * 2, 30000)               // 上限 30s
  }

}

