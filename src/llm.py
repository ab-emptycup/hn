from __future__ import annotations

import json
import os
from typing import Dict, List, Sequence

import httpx

from .models import CommentItem, CommentSummary, StoryItem, StorySummary, SummarySection


OPENAI_URL = "https://api.openai.com/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class LLMError(RuntimeError):
    pass


class LLMClient:
    def select_stories(
        self,
        interests: str,
        stories: Sequence[StoryItem],
    ) -> List[int]:
        raise NotImplementedError

    def summarize_story(
        self,
        interests: str,
        instructions: str,
        story: StoryItem,
        text: str,
    ) -> StorySummary:
        raise NotImplementedError

    def summarize_comment(
        self,
        instructions: str,
        story: StoryItem,
        comment: CommentItem,
    ) -> CommentSummary:
        raise NotImplementedError



def build_llm_client(provider: str, model_map: Dict[str, str]) -> LLMClient:
    name = provider.lower()
    if name == "openai":
        key = os.getenv("OPENAI_API_KEY")
        model = model_map.get("openai") or "gpt-4o-mini"
        if not key:
            raise LLMError("OPENAI_API_KEY missing in environment")
        return OpenAIClient(model, key)

    if name == "gemini":
        key = os.getenv("GEMINI_API_KEY")
        model = model_map.get("gemini") or "gemini-1.5-flash"
        if not key:
            raise LLMError("GEMINI_API_KEY missing in environment")
        return GeminiClient(model, key)

    raise LLMError(f"Unsupported provider {provider}")



class OpenAIClient(LLMClient):
    def __init__(self, model: str, key: str) -> None:
        self.model = model
        self.key = key

    def select_stories(
        self,
        interests: str,
        stories: Sequence[StoryItem],
    ) -> List[int]:
        prompt = _build_filter_prompt(interests, stories)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": _system_rules()},
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        data = self._post(payload)
        return _parse_filter_response(data)

    def summarize_story(
        self,
        interests: str,
        instructions: str,
        story: StoryItem,
        text: str,
    ) -> StorySummary:
        prompt = _build_story_prompt(interests, instructions, story, text)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": _system_rules()},
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        data = self._post(payload)
        return _parse_story_summary(data)

    def summarize_comment(
        self,
        instructions: str,
        story: StoryItem,
        comment: CommentItem,
    ) -> CommentSummary:
        prompt = _build_comment_prompt(instructions, story, comment)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": _system_rules()},
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        data = self._post(payload)
        return _parse_comment_summary(data)

    def _post(self, payload: Dict[str, object]) -> Dict[str, object]:
        headers = {"Authorization": f"Bearer {self.key}"}
        try:
            with httpx.Client(timeout=15) as client:
                res = client.post(OPENAI_URL, headers=headers, json=payload)
        except httpx.HTTPError as err:
            raise LLMError(f"OpenAI request failed: {err}") from err
        if res.status_code >= 400:
            raise LLMError(f"OpenAI request failed: {res.status_code} {res.text}")
        body = res.json()
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as err:
            raise LLMError("Malformed OpenAI response") from err
        try:
            return json.loads(content)
        except json.JSONDecodeError as err:
            raise LLMError("OpenAI response not JSON") from err



class GeminiClient(LLMClient):
    def __init__(self, model: str, key: str) -> None:
        self.model = model
        self.key = key

    def select_stories(
        self,
        interests: str,
        stories: Sequence[StoryItem],
    ) -> List[int]:
        prompt = _build_filter_prompt(interests, stories)
        data = self._post(prompt)
        return _parse_filter_response(data)

    def summarize_story(
        self,
        interests: str,
        instructions: str,
        story: StoryItem,
        text: str,
    ) -> StorySummary:
        prompt = _build_story_prompt(interests, instructions, story, text)
        data = self._post(prompt)
        return _parse_story_summary(data)

    def summarize_comment(
        self,
        instructions: str,
        story: StoryItem,
        comment: CommentItem,
    ) -> CommentSummary:
        prompt = _build_comment_prompt(instructions, story, comment)
        data = self._post(prompt)
        return _parse_comment_summary(data)

    def _post(self, prompt: str) -> Dict[str, object]:
        url = f"{GEMINI_URL}/{self.model}:generateContent?key={self.key}"
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": f"{_system_rules()}\n\n{prompt}"}],
                }
            ]
        }
        try:
            with httpx.Client(timeout=15) as client:
                res = client.post(url, json=payload)
        except httpx.HTTPError as err:
            raise LLMError(f"Gemini request failed: {err}") from err
        if res.status_code >= 400:
            raise LLMError(f"Gemini request failed: {res.status_code} {res.text}")
        body = res.json()
        try:
            text = body["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as err:
            raise LLMError("Malformed Gemini response") from err
        try:
            return json.loads(text)
        except json.JSONDecodeError as err:
            raise LLMError("Gemini response not JSON") from err



def _system_rules() -> str:
    return (
        "You synthesise Hacker News content. "
        "Output JSON only. "
        "For story summaries, produce thematic sections with descriptive headings and bullet lists grouped by topic. "
        "Do not split sections solely to satisfy bullet-count limits; keep bullets concise (under 160 characters). "
    )


def _build_filter_prompt(interests: str, stories: Sequence[StoryItem]) -> str:
    chunks = []

    for s in stories:
        parts = [
            f"id: {s.id}",
            f"title: {s.title}",
        ]
        if s.by:
            parts.append(f"author: {s.by}")
        if s.score is not None:
            parts.append(f"score: {s.score}")
        if s.url:
            parts.append(f"url: {s.url}")
        if s.descendants is not None:
            parts.append(f"comments: {s.descendants}")
        chunks.append(" | ".join(parts))

    body = "\n".join(chunks)
    return (
        "Interests prompt:\n"
        f"{interests}\n\n"
        "Consider the Hacker News stories below. "
        "Return JSON {\"selected_ids\": [int, ...]} ranked by relevance. "
        "Stories:\n"
        f"{body}"
    )


def _build_story_prompt(interests: str, instructions: str, story: StoryItem, text: str) -> str:
    extra = ""
    clean_instructions = instructions.strip()
    if clean_instructions:
        extra = f"\n\nUser summary instructions:\n{clean_instructions}"
    return (
        "Summarise the article for bookmarking. "
        "Return JSON {\"sections\": [{\"heading\": \"\", \"bullets\": [...]}], \"link\": \"\"}. "
        "Each section must have a descriptive heading that reflects what the bullets cover "
        "(for example: Why it matters, Implementation details, How to join). "
        "Group related bullets into the same section even if that section contains many bullets. "
        "Story metadata:\n"
        f"title: {story.title}\n"
        f"url: {story.url or ''}\n"
        f"author: {story.by or ''}\n"
        f"posted_at: {story.time or 0}\n"
        "Full text excerpt:\n"
        f"{text}\n\n"
        "Focus on:\n"
        f"{interests}"
        f"{extra}"
    )


def _build_comment_prompt(instructions: str, story: StoryItem, comment: CommentItem) -> str:
    text = comment.text or ""
    extra = ""
    clean_instructions = instructions.strip()
    if clean_instructions:
        extra = f"\n\nUser summary instructions:\n{clean_instructions}"
    return (
        "Summarise the Hacker News comment with a one-line heading plus supporting bullets. "
        "Return JSON {\"heading\": \"\", \"bullets\": [...]} where heading is a concise sentence (<=120 chars) "
        "that captures the comment's main point, and bullets expand on evidence, tone, and calls to action. "
        f"Story title: {story.title}\n"
        f"Comment author: {comment.by or ''}\n"
        f"Comment text:\n{text}"
        f"{extra}"
    )


def _parse_filter_response(data: Dict[str, object]) -> List[int]:
    raw = data.get("selected_ids")
    if not isinstance(raw, list):
        raise LLMError("LLM filter response missing selected_ids")
    result = []
    for item in raw:
        try:
            result.append(int(item))
        except (TypeError, ValueError):
            continue
    return result


def _parse_story_summary(data: Dict[str, object]) -> StorySummary:
    sections = _parse_sections(data.get("sections"))
    if not sections:
        sections = _parse_legacy_sections(data.get("bullet_sets"))

    if not sections:
        raise LLMError("No bullets produced")

    link = ""
    raw_link = data.get("link")
    if isinstance(raw_link, str):
        link = raw_link.strip()

    return StorySummary(sections=sections, link=link)


def _parse_comment_summary(data: Dict[str, object]) -> CommentSummary:
    raw = data.get("bullets")
    if not isinstance(raw, list):
        raise LLMError("LLM comment response missing bullets")
    clean = _clean_bullets(raw, limit=12)
    if not clean:
        raise LLMError("Comment summary empty")

    heading = ""
    raw_heading = data.get("heading")
    if isinstance(raw_heading, str):
        heading = raw_heading.strip()
    if not heading and clean:
        heading = _derive_comment_heading(clean[0])
    if not heading:
        heading = "Comment overview"
    return CommentSummary(heading=heading[:160], bullets=clean)


def _parse_sections(raw_sections: object) -> List[SummarySection]:
    sections: List[SummarySection] = []
    if not isinstance(raw_sections, list):
        return sections

    for idx, entry in enumerate(raw_sections, start=1):
        if not isinstance(entry, dict):
            continue
        heading = str(entry.get("heading") or "").strip()
        raw_bullets = entry.get("bullets")
        if not isinstance(raw_bullets, list):
            continue
        bullets = _clean_bullets(raw_bullets)
        if not bullets:
            continue
        if not heading:
            heading = _default_heading(idx)
        sections.append(SummarySection(heading=heading, bullets=bullets))
    return sections


def _parse_legacy_sections(raw_sets: object) -> List[SummarySection]:
    sections: List[SummarySection] = []
    if not isinstance(raw_sets, list):
        return sections

    for idx, block in enumerate(raw_sets, start=1):
        if not isinstance(block, list):
            continue
        bullets = _clean_bullets(block)
        if not bullets:
            continue
        heading = "Key points" if idx == 1 else f"Additional context {idx}"
        sections.append(SummarySection(heading=heading, bullets=bullets))
    return sections


def _clean_bullets(raw: List[object], limit: int = 40) -> List[str]:
    bullets: List[str] = []
    for line in raw:
        if len(bullets) >= limit:
            break
        text = str(line).strip()
        if not text:
            continue
        bullets.append(text[:160])
    return bullets


def _default_heading(index: int) -> str:
    return "Key points" if index == 1 else f"Section {index}"


def _derive_comment_heading(source: str) -> str:
    text = source.strip()
    if not text:
        return ""
    if len(text) > 160:
        text = text[:157].rstrip() + "..."
    return text
