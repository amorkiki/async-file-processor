import re
import csv
from sqlmodel import Session
from ..adapters.source.douyin_archive import DouyinArchiveAdapter
from ..adapters.source.mock import MockAdapter
from ..adapters.source.official_export import OfficialExportAdapter
from app.models import Task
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

    # markdown 格式导出
    path = out_dir / f"{source}-{task.id}.md"
    path.write_text(_render_md(entries, source), encoding="utf-8")

    # csv 格式导出
    csv_path = out_dir / f"{source}-{task.id}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "video_id",
                "title",
                "author",
                "tags",
                "folder",
                "entries",
                "media_type",
                "published_at",
                "url",
            ]
        )
        for e in entries:
            w.writerow(
                [
                    e.video_id,
                    e.title,
                    e.author or "",
                    "|".join(e.tags),
                    e.folder or "",
                    "|".join(e.entries),
                    e.media_type,
                    e.published_at.isoformat() if e.published_at else "",
                    e.url or "",
                ]
            )

    task.message = f"已归档 {len(entries)} 条"
    task.progress = 100
    task.result_path = str(path)  # md 文件
    db.commit()


def _esc(v, limit: int = 80) -> str:
    if not v:
        return ""
    s = str(v).replace("\r", " ").replace("\n", " ")  # 换行 → 空格（否则断表）
    s = s.replace("|", "\\|")  # 竖线 → 转义
    s = " ".join(s.split())  # 压缩连续空白
    return s if len(s) <= limit else s[:limit] + "…"  # 长标题截断


def _clean_title(t: str) -> str:
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"#\S+", "", t)
    return " ".join(t.split())


def _render_md(entries, source: str) -> str:
    lines = [
        "| 标题 | 作者 | 话题 | 收藏夹 | 类型 | 链接 |",
        "|:--|:--|:--|:--|:--|:--|",
    ]
    for e in entries:
        link = f"[打开]({e.url})" if e.url else ""
        label = " / ".join(ENTRY_LABELS.get(x, x) for x in e.entries)
        title = f"[{e.title}]({e.url})" if e.url else e.title  # url 为空 → 纯文本
        subject = " ".join(f"#{x}" for x in e.tags[:5])
        lines.append(
            f"| {_esc(_clean_title(title))} | {_esc(e.author)} | {_esc(subject)} | {_esc(e.folder)} | {label} | {link} |"
        )
    return "\n".join(lines) + "\n"


PLUGIN = {"name": "archive", "runner": run_archive}
