from typing import Dict, Callable, Awaitable, Optional
from sqlalchemy.orm import Session
from app.models import Task

# 执行器类型：接收 Task 和 Session，返回 Awaitable[None]
TaskRunnerFn = Callable[[Task, Session], Awaitable[None]]


class RunnerRegistry:
    def __init__(self):
        self._runners: Dict[str, TaskRunnerFn] = {}
        self._sources: dict[str, str] = {}

    def register(
        self, name: str, runner: TaskRunnerFn, source: str = "unknown"
    ) -> None:
        if name in self._runners and self._runners[name] is not runner:
            raise ValueError(f"插件名冲突: {name}")
        self._runners[name] = runner
        self._sources[name] = source
        print(f"📌 已注册执行器: {name}（来自 {source}）")

    def get(self, name: str) -> Optional[TaskRunnerFn]:
        return self._runners.get(name)

    def has(self, name: str) -> bool:
        return name in self._runners

    def list(self) -> list:
        return list(self._runners.keys())


# ---------- 全局单例 ----------
_registry: Optional[RunnerRegistry] = None


def get_registry() -> RunnerRegistry:
    """获取全局注册表单例"""
    global _registry
    if _registry is None:
        _registry = RunnerRegistry()
    return _registry


def get_runner(name: str) -> Optional[TaskRunnerFn]:
    """便捷方法：获取执行器"""
    return get_registry().get(name)
