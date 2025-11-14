from __future__ import annotations

import html
import re
from typing import List, Optional

import httpx

from .models import CommentItem, StoryItem, build_comment, build_story


TOP_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{id}.json"


class HNError(RuntimeError):
    pass


class HNService:
    def __init__(self) -> None:
        self.client = httpx.Client(timeout=10)

    def fetch_top_story_ids(self, limit: int) -> List[int]:
        try:
            res = self.client.get(TOP_URL)
        except httpx.HTTPError as err:
            raise HNError(f"Failed to reach Hacker News: {err}") from err
        if res.status_code >= 400:
            raise HNError(f"Failed to load top stories {res.status_code}")
        ids = res.json()
        if not isinstance(ids, list):
            raise HNError("Top stories payload malformed")
        return [int(i) for i in ids[:limit]]

    def fetch_story(self, story_id: int) -> StoryItem:
        data = self._get_item(story_id)
        return build_story(data)

    def fetch_comment(self, comment_id: int) -> CommentItem:
        data = self._get_item(comment_id)
        return build_comment(data)

    def fetch_article_text(self, story: StoryItem) -> str:
        if story.text:
            return _strip_html(story.text)

        if not story.url:
            return ""

        try:
            res = self.client.get(story.url, follow_redirects=True)
        except httpx.HTTPError:
            return ""

        if res.status_code >= 400:
            return ""

        body = res.text
        return _collapse_whitespace(_strip_html(body))[:5000]

    def close(self) -> None:
        self.client.close()

    def _get_item(self, item_id: int) -> dict:
        try:
            res = self.client.get(ITEM_URL.format(id=item_id))
        except httpx.HTTPError as err:
            raise HNError(f"Failed to reach Hacker News: {err}") from err
        if res.status_code >= 400:
            raise HNError(f"Failed to load item {item_id}")
        data = res.json()
        if not isinstance(data, dict):
            raise HNError(f"Invalid item payload {item_id}")
        return data



def _strip_html(value: Optional[str]) -> str:
    if not value:
        return ""

    text = html.unescape(value)
    clean = re.sub(r"<[^>]+>", " ", text)
    return clean



def _collapse_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
