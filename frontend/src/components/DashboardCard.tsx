import { useCallback, useEffect, useState } from "react"
import { type TaskCreate, type TaskOut, type TaskStatus } from '@/api/schema'
import { createTask, fetchTasks } from "@/api/tasks"
import { subscribeTaskEvents, type TaskEvent } from "@/api/events"
import { Toaster, toast } from 'sonner';
import { TooltipProvider } from "@/components/ui/tooltip"
import { Button } from "@/components/ui/button"
import TaskForm from "@/components/TaskForm"
import ProgressCard from "@/components/ProgressCard"
import TaskList from "@/components/TaskList"


export default function Dashboard({ onLogout }: { onLogout: () => void }) {
  const [tasks, setTasks] = useState<TaskOut[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [cancellingIds, setCancellingIds] = useState<Set<string>>(new Set())

  const refreshTasks = useCallback(async () => {
    try {
      const data = await fetchTasks();
      setTasks(data.items)
    } catch (error) {
      console.log('刷新列表失败:', error)
    }
  }, [])

  const handleSubmit = async (formData: TaskCreate) => {
    setLoading(true);
    try {
      const result = await createTask(formData);
      // result要插入新任务到最前面（后端按 created_at 降序，新任务应在前）
      // 构造 TaskOut 占位， 之后通过轮询刷新列表获取真实数据
      const tempTask: TaskOut = {
        id: result.task_id,
        type: formData.type,
        source_name: null,
        status: 'pending',
        progress: 0,
        message: null,
        created_at: new Date().toISOString(),
      }
      setTasks(prev => [tempTask, ...prev]);
      await refreshTasks();
      toast.success('任务已提交，正在处理中...');
    } catch (error) {
      toast.error(error.message || '提交失败，请重试')
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const ctrl = new AbortController();
    const buffer: TaskEvent[] = [];
    let ready = false;

    const applyEvent = (e: TaskEvent) => setTasks(prev => prev.map(t => t.id === e.task_id ? { ...t, status: e.status as TaskStatus, progress: e.progress, message: e.message } : t))

    // 每次连上（首次或重连）都跑：缓冲 → 快照 → 回放
    const sync = async () => {
      ready = false;
      await refreshTasks();               // ③ 拉快照（基线）
      ready = true
      buffer.forEach(e => applyEvent(e))  // ④ 回放缓冲（期间到达的事件）
      buffer.length = 0
    }

    // ① 订阅先建
    subscribeTaskEvents(
      e => {
        if (ready) applyEvent(e)
        else buffer.push(e)               // ② 快照没回来之前 → 缓冲
      },
      sync,                              // onOpen
      ctrl.signal).catch(err => console.error("SSE 断开", err)
      )


    return () => ctrl.abort();
  }, [refreshTasks])

  // 计算当前活跃任务（第一个非终态）
  const activeTask = tasks.find((task) => task.status === 'pending' || task.status === 'running')


  const handleCancel = async (taskId: string) => {
    setCancellingIds(prev => new Set(prev).add(taskId))
    try {
      const { cancelTask } = await import('@/api/tasks');
      await cancelTask(taskId)
    } catch (error) {
      toast.error(error.message)
    } finally {
      setCancellingIds(prev => { const n = new Set(prev); n.delete(taskId); return n })
      await refreshTasks()
    }
  }

  return (
    <>
      <TooltipProvider>
        <Toaster position="top-center" />
        <div className="min-h-screen bg-background p-8 flex flex-col items-center">
          <h1 className="text-2xl font-bold text-primary mb-10 tracking-wider">异步文件处理平台</h1>
          {/* 三栏布局 */}
          <main className="w-full max-w-6xl grid grid-cols-1 md:grid-cols-3 gap-6">
            <TaskForm onSubmit={handleSubmit} loading={loading}></TaskForm>
            <ProgressCard activeTask={activeTask} onCancel={handleCancel} cancellingIds={cancellingIds}></ProgressCard>
            <TaskList tasks={tasks} onCancel={handleCancel} cancellingIds={cancellingIds}></TaskList>
          </main>
          <div className="mt-10">
            <Button variant="outline" size="sm" onClick={onLogout}>退出登录</Button>
          </div>
        </div>
      </TooltipProvider>
    </>
  )
}