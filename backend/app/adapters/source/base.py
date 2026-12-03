import json
from pydantic import BaseModel, Field
from typing import Protocol, Literal
from datetime import datetime


class StandardEntry(BaseModel):
    video_id: str
    entries: list[Literal["liked", "favorite"]] = Field(min_length=1)
    source: str
    title: str
    author: str | None = None
    media_type: Literal["video", "image"] = Field(default="video")
    published_at: datetime | None = None
    collected_at: datetime | None = None
    url: str | None = None
    folder: str | None = None
    music: dict[str, str] | None = None
    tags: list[str] = Field(default_factory=list)
    cover_url: str | None = None
    stats: dict[str, int] | None = None
    duration_seconds: float | None = None
    extra: dict = Field(default_factory=dict)


class SourceAdapter(Protocol):
    name: str

    def fetch(self, params: dict) -> list[StandardEntry]: ...


class SourceFormatError(Exception):
    """
    “这份文件我认不了”（用户输入问题）
    """
