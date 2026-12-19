import { useState } from "react";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";

interface CancelTaskButtonProps {
  taskId: string;
  onCancel: (taskId: string) => Promise<void>;
  variant?: "destructive" | "outline" | "ghost";
  size?: "default" | "sm" | "lg";
  className?: string;
  disabled?: boolean;
  cancelling?: boolean
  canCancel?: boolean
}

function CancelTaskButton({
  taskId,
  onCancel,
  variant = "destructive",
  size = "default",
  className = "",
  disabled = false,
  cancelling = false,
  canCancel = true
}: CancelTaskButtonProps) {
  const [isDialogOpen, setIsDialogOpen] = useState(false);

  const handleCancelClick = () => {
    setIsDialogOpen(true);
  }

  const handleCancelConfirm = async () => {
    try {
      await onCancel(taskId);
    } finally {
      setIsDialogOpen(false);
    }
  }

  return (
    <>
      <Button
        variant={variant}
        size={size}
        className={className}
        onClick={handleCancelClick}
        disabled={disabled || cancelling}
      >
        取消任务
      </Button>

      <AlertDialog open={isDialogOpen && canCancel} onOpenChange={setIsDialogOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>确认取消任务？</AlertDialogTitle>
            <AlertDialogDescription>
              此操作将停止该任务的执行，已处理的数据将不会保留。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>继续执行</AlertDialogCancel>
            <AlertDialogAction onClick={handleCancelConfirm} className="bg-destructive text-destructive-foreground hover:bg-destructive/90" disabled={disabled || cancelling}>
              {cancelling ? '取消中...' : '确认取消'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}

export default CancelTaskButton