from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import List

import yaml

from .models import BookmarkEntry, StoryItem


class BookmarkStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def list_bookmarks(self) -> List[BookmarkEntry]:
        entries = self._read_raw()
        items: List[BookmarkEntry] = []

        for row in entries:
            title = str(row.get("title") or "")
            url = str(row.get("url") or "")
            saved_at = str(row.get("saved_at") or "")
            summary = str(row.get("summary") or "")
            try:
                stamp = datetime.fromisoformat(saved_at)
            except ValueError:
                stamp = datetime.now(timezone.utc)
            items.append(
                BookmarkEntry(title=title, url=url, saved_at=stamp, summary=summary)
            )

        return items

    def toggle_story(self, story: StoryItem, summary: str = "") -> None:
        entries = self._read_raw()
        url = story.url or ""
        title = story.title
        summary_text = summary or ""
        updated = []
        removed = False

        for row in entries:
            if row.get("url") == url:
                removed = True
                continue
            updated.append(row)

        if not removed:
            updated.append(
                {
                    "title": title,
                    "url": url,
                    "summary": summary_text,
                    "saved_at": datetime.now(timezone.utc).isoformat(),
                }
            )

        self._write_raw(updated)

    def _read_raw(self) -> List[dict]:
        if not self.path.exists():
            return []

        text = self.path.read_text()
        data = yaml.safe_load(text) or []
        if not isinstance(data, list):
            return []
        return [row for row in data if isinstance(row, dict)]

    def _write_raw(self, entries: List[dict]) -> None:
        text = yaml.safe_dump(entries, sort_keys=False)
        self.path.write_text(text)
