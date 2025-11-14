from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class StoryItem:
    id: int
    title: str
    url: Optional[str]
    by: Optional[str]
    score: Optional[int]
    time: Optional[int]
    descendants: Optional[int] = None
    text: Optional[str] = None
    kids: List[int] = field(default_factory=list)


@dataclass
class CommentItem:
    id: int
    by: Optional[str]
    text: Optional[str]
    time: Optional[int]
    kids: List[int] = field(default_factory=list)


@dataclass
class SummarySection:
    heading: str
    bullets: List[str]


@dataclass
class StorySummary:
    sections: List[SummarySection]
    link: str


@dataclass
class CommentSummary:
    heading: str
    bullets: List[str]


@dataclass
class BookmarkEntry:
    title: str
    url: str
    saved_at: datetime
    summary: str = ""


def build_story(data: Dict[str, Any]) -> StoryItem:
    kids = data.get("kids") or []
    return StoryItem(
        id=data.get("id") or 0,
        title=data.get("title") or "",
        url=data.get("url"),
        by=data.get("by"),
        score=data.get("score"),
        time=data.get("time"),
        descendants=data.get("descendants"),
        text=data.get("text"),
        kids=list(kids),
    )


def build_comment(data: Dict[str, Any]) -> CommentItem:
    kids = data.get("kids") or []
    return CommentItem(
        id=data.get("id") or 0,
        by=data.get("by"),
        text=data.get("text"),
        time=data.get("time"),
        kids=list(kids),
    )
