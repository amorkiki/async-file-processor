from .base import SourceFormatError, StandardEntry


class MockAdapter:
    """mock 仅用于验证格式"""

    name = "mock"

    def fetch(self, params: dict) -> list[StandardEntry]:
        count = params.get("count")
        count = 3 if count is None else int(count)

        return [StandardEntry.model_validate(self._make(i)) for i in range(count)]

    def _make(self, i: int) -> dict:
        return {
            "video_id": f"mock-{i:03d}",
            "entries": ["liked"],
            "source": self.name,
            "author": f"mock-author-{i:03d}",
            "title": f"mock-title-{i:03d}",
            "media_type": "video",
            "published_at": "2026-12-01T05:08:11.715Z",
            "duration_seconds": 200,
        }
