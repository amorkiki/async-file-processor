import csv
from pathlib import Path
from .base import SourceFormatError, StandardEntry


class OfficialExportAdapter:
    name = "official_export"

    def fetch(self, params: dict) -> list[StandardEntry]:
        path = params.get("file_path")
        if not path:
            raise ValueError("缺少 file_path")

        raws = self._extract_records(path)
        entry = params.get("entry", "favorite")
        return [
            StandardEntry.model_validate(self._to_standard(r, entry, i))
            for i, r in enumerate(raws)
        ]

    def _extract_records(self, path: str) -> list[dict]:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []

            if "title" not in fieldnames or "url" not in fieldnames:
                raise SourceFormatError("缺少必需列: title / url")
            return list(reader)

    def _to_standard(self, raw: dict, entry: str, i: int) -> dict:
        tags = [t.strip() for t in (raw.get("tags") or "").split("|") if t.strip()]
        return {
            "video_id": (raw.get("url") or "").strip() or f"official-{i:04d}",
            "entries": [entry],
            "title": raw.get("title"),
            "source": self.name,
            "author": raw.get("author") or None,
            "url": raw.get("url") or None,
            "tags": tags,
            "collected_at": raw.get("collect_time") or None,
            "folder": raw.get("folder") or None,
            "published_at": None,
        }
