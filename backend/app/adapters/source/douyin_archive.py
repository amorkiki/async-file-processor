import json
from pathlib import Path
from .base import SourceFormatError, StandardEntry

part_list = ["liked_videos", "favorite_videos"]
MAPPED_KEYS = [
    "videoId",
    "title",
    "mediaType",
    "music",
    "topics",
    "folder",
    "coverUrl",
    "occurredAt",
    "url",
    "author",
    "stats",
    "published_at",
]


class DouyinArchiveAdapter:
    name = "douyin_export"

    def fetch(self, params: dict) -> list[StandardEntry]:
        path = params.get("file_path")
        if not path:
            raise ValueError("缺少 file_path")

        data = json.loads(Path(path).read_text(encoding="utf-8"))
        part, raw = self._extract_records(data)
        return [StandardEntry.model_validate(self._to_standard(part, r)) for r in raw]

    def _extract_records(self, data: dict) -> list[dict]:
        # 1. 校验：顶层结构认不认得
        # 2. 从 parts / records 里取出条目列表
        if not isinstance(data, dict):
            raise SourceFormatError("顶层不是对象")

        parts = data.get("parts")
        if not isinstance(parts, list) or not parts:
            raise SourceFormatError(f"未知 parts: {parts!r}")

        part = parts[0]
        if part not in part_list:
            raise SourceFormatError(f"未知 part: {part}")

        records = data.get("records")
        if not isinstance(records, dict) or not isinstance(records.get(part), list):
            raise SourceFormatError(f"records 里没有: {part}")

        raws = records[part]

        return (part, raws)

    def _to_standard(self, part: str, raw: dict) -> dict:
        m = raw.get("music") or {}
        s = raw.get("stats") or {}
        return {
            "video_id": raw.get("videoId"),
            "entries": {"favorite_videos": ["favorite"], "liked_videos": ["liked"]}[
                part
            ],
            "title": raw.get("title"),
            "source": self.name,
            "author": raw.get("author") or None,
            "url": raw.get("url") or None,
            "collected_at": raw.get("occurredAt") or None,
            "media_type": raw.get("mediaType"),
            "music": (
                {
                    "id": m.get("id"),
                    "title": m.get("title"),
                }
                if m.get("id") and m.get("title")
                else None
            ),
            "tags": raw.get("topics") or [],
            "folder": raw.get("folder"),
            "cover_url": raw.get("cover_url") or raw.get("coverUrl"),
            "stats": {
                "play": s.get("playCount"),
                "digg": s.get("diggCount"),
                "comment": s.get("commentCount"),
                "share": s.get("shareCount"),
                "collect": s.get("collectCount"),
            },
            "published_at": raw.get("publishedAt"),
            "extra": {k: v for k, v in raw.items() if k not in MAPPED_KEYS},
        }
