from __future__ import annotations

import concurrent.futures
from typing import Dict, List

import click

from .app import HNApp
from .bookmarks import BookmarkStore
from .config import load_config
from .env import load_env
from .client import HNError, HNService
from .llm import LLMClient, LLMError, build_llm_client
from .models import CommentItem, CommentSummary, StoryItem, StorySummary, SummarySection


MAX_FETCH_WORKERS = 16


@click.command()
@click.option(
    "-f",
    "--filter",
    "apply_filter",
    is_flag=True,
    help="Enable LLM filtering of front-page stories (disabled by default).",
)
@click.option(
    "-l",
    "--lazy",
    "lazy_flag",
    is_flag=True,
    help="Lazy load summaries instead of preloading them in the background.",
)
def run_cli(apply_filter: bool, lazy_flag: bool) -> None:
    cfg = load_config()
    load_env(cfg.env_path)
    cfg.lazy_loading = cfg.lazy_loading or lazy_flag

    click.echo("Configuring LLM provider...", err=True)
    offline_notice = None

    try:
        llm = build_llm_client(
            cfg.provider,
            {"openai": cfg.openai_model, "gemini": cfg.gemini_model},
        )
    except LLMError as err:
        click.echo(f"LLM unavailable: {err}", err=True)
        offline_notice = str(err)
        llm = _OfflineLLMClient(str(err))

    service = HNService()
    bookmarks = BookmarkStore(cfg.bookmarks_path)

    click.echo("Fetching Hacker News front page...", err=True)
    try:
        stories = _gather_stories(service, cfg.headline_limit, cfg.min_score)
        click.echo(f"Fetched {len(stories)} stories", err=True)
        story_texts: Dict[int, str] = {}
    except HNError as err:
        click.echo(f"Failed to fetch Hacker News: {err}", err=True)
        offline_notice = f"Hacker News unavailable: {err}"
        stories = [_build_offline_story(str(err))]
        story_texts = {stories[0].id: str(err)}

    if apply_filter:
        click.echo("Filtering stories based on your interests(.md)", err=True)
        selected = _filter_stories(llm, cfg.interests_text, stories, cfg.headline_limit)
        click.echo(f"Using {len(selected)} stories after filtering", err=True)
    else:
        selected = stories[: cfg.headline_limit]

    status_text = offline_notice
    if offline_notice and not selected:
        status_text = f"{offline_notice}. No stories available."

    click.echo("Launching interface (press ESC to quit)...", err=True)
    app = HNApp(cfg, selected, service, llm, bookmarks, story_texts, status_text)

    try:
        app.run()
    finally:
        service.close()



def _gather_stories(service: HNService, limit: int, min_score: int) -> List[StoryItem]:
    target = max(limit * 2, limit + 5)
    ids = service.fetch_top_story_ids(target)
    if not ids:
        return []

    stories_by_id: Dict[int, StoryItem] = {}
    worker_count = min(MAX_FETCH_WORKERS, len(ids)) or 1

    with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as executor:
        future_map = {
            executor.submit(service.fetch_story, story_id): story_id for story_id in ids
        }
        for future in concurrent.futures.as_completed(future_map):
            story_id = future_map[future]
            try:
                story = future.result()
            except HNError as err:
                click.echo(f"Skip story {story_id}: {err}", err=True)
                continue
            if story.score is not None and story.score < min_score:
                continue
            stories_by_id[story_id] = story

    ordered: List[StoryItem] = []
    for story_id in ids:
        story = stories_by_id.get(story_id)
        if story:
            ordered.append(story)
    return ordered



def _filter_stories(
    llm: LLMClient,
    interests: str,
    stories: List[StoryItem],
    limit: int,
) -> List[StoryItem]:
    try:
        selected_ids = llm.select_stories(interests, stories)
    except LLMError:
        selected_ids = [story.id for story in stories]

    seen = set()
    chosen: List[StoryItem] = []

    for story in stories:
        if story.id not in selected_ids:
            continue
        if story.id in seen:
            continue
        chosen.append(story)
        seen.add(story.id)
        if len(chosen) >= limit:
            break

    if not chosen:
        chosen = stories[:limit]

    return chosen



class _OfflineLLMClient(LLMClient):
    def __init__(self, reason: str) -> None:
        self.reason = reason

    def select_stories(
        self,
        interests: str,
        stories: List[StoryItem],
    ) -> List[int]:
        return [story.id for story in stories]

    def summarize_story(
        self,
        interests: str,
        instructions: str,
        story: StoryItem,
        text: str,
    ) -> StorySummary:
        bullets = [
            "LLM offline fallback used.",
            f"Reason: {self.reason}"[:160],
            f"Story title: {story.title}"[:160],
        ]
        sections = [SummarySection(heading="Offline summary", bullets=bullets)]
        link = story.url or ""
        return StorySummary(sections=sections, link=link)

    def summarize_comment(
        self,
        instructions: str,
        story: StoryItem,
        comment: CommentItem,
    ) -> CommentSummary:
        bullets = [
            "LLM offline fallback used.",
            f"Unable to summarise comment by {comment.by or 'unknown'}",
        ]
        heading = f"{comment.by or 'Unknown commenter'} – summary unavailable"
        return CommentSummary(heading=heading[:160], bullets=bullets)


def _build_offline_story(reason: str) -> StoryItem:
    return StoryItem(
        id=0,
        title="Offline mode: unable to reach Hacker News",
        url="",
        by=None,
        score=None,
        time=None,
        descendants=None,
        text=f"Reason: {reason}",
        kids=[],
    )
