import { BASE_URL, TOKEN_KEY } from "./client";

export type TaskEvent = {
  task_id: string;
  tenant_id: string;
  status: string;
  progress: number;
  message: string | null;
}

export async function subscribeTaskEvents(
  onEvent: (e: TaskEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const token = localStorage.getItem(TOKEN_KEY);
  const res = await fetch(`${BASE_URL}/tasks/events`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    signal
  });
  if (!res.ok || !res.body) throw new Error(`SSE 连接失败: ${res.status}`);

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