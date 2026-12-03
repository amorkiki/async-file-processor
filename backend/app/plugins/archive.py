from ..adapters.source.douyin_archive import DouyinArchiveAdapter
from ..adapters.source.mock import MockAdapter
from ..adapters.source.official_export import OfficialExportAdapter
from sqlmodel import Session
from app.models import Task
from datetime import datetime, timezone
from app.core.config import OUTPUT_DIR

ADAPTERS = {
    c.name: c for c in (MockAdapter, DouyinArchiveAdapter, OfficialExportAdapter)
}
ENTRY_LABELS = {"liked": "喜欢", "favorite": "收藏"}


async def run_archive(task: Task, db: Session) -> None:
    source = task.params.get("source")
    adapter_cls = ADAPTERS.get(source)
    if adapter_cls is None:
        raise ValueError(f"未知来源: {source}，可用: {sorted(ADAPTERS)}")
    entries = adapter_cls().fetch(task.params)

    out_dir = OUTPUT_DIR / "archive"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{source}-{task.id}.md"
    path.write_text(_render_md(entries, source), encoding="utf-8")

    task.message = f"已归档 {len(entries)} 条"
    db.commit()


def _render_md(entries, source: str) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# 归档 · {source}",
        f"- 共 {len(entries)} 条",
        f"- 生成时间: {now}",
        "",
    ]
    for e in entries:
        label = " / ".join(ENTRY_LABELS.get(x, x) for x in e.entries)
        title = f"[{e.title}]({e.url})" if e.url else e.title  # url 为空 → 纯文本
        meta = " · ".join(v for v in (e.author, e.folder, label) if v)
        lines.append(f"- {title} — {meta}" if meta else f"- {title}")
    return "\n".join(lines) + "\n"


PLUGIN = {"name": "archive", "runner": run_archive}
