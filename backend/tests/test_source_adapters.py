import json
import pytest
from pathlib import Path
from app.adapters.source.base import StandardEntry, SourceFormatError
from app.adapters.source.douyin_archive import DouyinArchiveAdapter
from app.adapters.source.mock import MockAdapter
from app.adapters.source.official_export import OfficialExportAdapter

FIXTURES = Path(__file__).parent / "fixtures"

CACES = {
    "douyin_export": (
        DouyinArchiveAdapter,
        {"file_path": str(FIXTURES / "douyin/favorites.json")},
    ),
    "mock": (MockAdapter, {"count": 2}),
    "official_export": (
        OfficialExportAdapter,
        {"file_path": str(FIXTURES / "official/sample.csv")},
    ),
}

FILE_CASES = {
    "douyin_export": CACES["douyin_export"],
    "official_export": CACES["official_export"],
}


@pytest.mark.parametrize("name", list(CACES))
def test_returns_standard_entries(name):
    cls, params = CACES[name]
    entries = cls().fetch(params)
    assert entries
    assert all(type(e) is StandardEntry for e in entries)
    assert all(
        set(e.model_dump(exclude_none=True)) <= set(StandardEntry.model_fields)
        for e in entries
    )


@pytest.mark.parametrize("name", list(FILE_CASES))
def test_bad_json_raises(name, tmp_path):
    cls, _ = FILE_CASES[name]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"foo": 1}), encoding="utf-8")
    with pytest.raises(SourceFormatError):
        cls().fetch({"file_path": str(bad)})


@pytest.mark.parametrize("name", list(FILE_CASES))
def test_missing_path_raises(name):
    cls, _ = FILE_CASES[name]
    with pytest.raises(ValueError):
        cls().fetch({})
