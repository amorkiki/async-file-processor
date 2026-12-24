from prometheus_client import Counter, Gauge

task_finished_total = Counter(
    "task_finished_total",
    "Tasks that reached a terminal state",
    ["status"],
)

tasks_pending = Gauge("tasks_pending", "Current number of pending tasks")
