import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card"
import TaskItem from '@/components/TaskItem';
import type { TaskOut } from '@/api/schema';

interface TaskListProps {
  tasks: TaskOut[];
  onCancel: (taskId: string) => Promise<void>;
  cancellingIds: Set<string>
}


function TaskList({ tasks, onCancel, cancellingIds }: TaskListProps) {

  return (
    <Card className="max-h-[500px]">
      <CardHeader className="text-center">
        <CardTitle>任务记录</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2 h-full overflow-y-auto">
        {tasks.length === 0 ? (<p className="text-center text-muted-foreground">暂无任务</p>) : (
          tasks.map(task => (
            <TaskItem key={task.id} task={task} onCancel={onCancel} cancellingIds={cancellingIds}></TaskItem>
          ))
        )}
      </CardContent>
    </Card>
  )
}

export default TaskList
