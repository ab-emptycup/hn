from __future__ import annotations

import asyncio
from typing import Awaitable, Dict, List, Optional, Set

from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import Footer, Header, Tree
from textual.widgets.tree import TreeNode

from .bookmarks import BookmarkStore
from .config import AppConfig
from .client import HNService
from .llm import LLMClient, LLMError
from .models import CommentSummary, StoryItem, StorySummary

HEADLINE_STYLE = "bold deep_sky_blue3"
SUMMARY_HEADING_STYLE = "bold medium_purple3"
SUMMARY_BULLET_STYLE = "plum2"
COMMENT_HEADING_STYLE = "bold spring_green3"
COMMENT_TEXT_STYLE = "spring_green2"


class HNApp(App[None]):
    CSS = """
    Screen {
        layout: vertical;
    }

    #story-tree {
        padding: 1;
    }
    """

    BINDINGS = [
        Binding("escape", "quit_app", "Quit"),
        Binding("enter", "toggle_expand", "Expand"),
        Binding("right", "toggle_expand", "Expand"),
        Binding("left", "collapse_node", "Collapse"),
        Binding("backspace", "collapse_node", "Collapse"),
        Binding("space", "toggle_bookmark", "Bookmark"),
        Binding("b", "toggle_bookmark", "Bookmark", priority=True),
    ]

    def __init__(
        self,
        cfg: AppConfig,
        stories: List[StoryItem],
        service: HNService,
        llm: LLMClient,
        bookmarks: BookmarkStore,
        story_texts: Dict[int, str],
        status_text: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.stories = stories
        self.service = service
        self.llm = llm
        self.bookmarks = bookmarks
        self.story_texts = story_texts
        self.story_summaries: Dict[int, StorySummary] = {}
        self.story_comments: Dict[int, List[CommentSummary]] = {}
        self.status_text = status_text
        self._tree: Optional[Tree[None]] = None
        self.story_nodes: Dict[int, TreeNode] = {}
        self._tasks: Set[asyncio.Task] = set()

    async def on_mount(self) -> None:  # type: ignore[override]
        if not self.cfg.lazy_loading:
            self._start_task(self._preload_summaries())

    async def on_key(self, event: events.Key) -> None:
        char = (event.character or "").lower() if event.character else ""
        if char in (" ", "b"):
            event.stop()
            await self.action_toggle_bookmark()
            return
        event.prevent_default()

    def compose(self) -> ComposeResult:
        yield Header()

        root_label = "Hacker News Headlines"
        self._tree = Tree(root_label, id="story-tree")
        tree = self._tree
        tree.root.expand()

        if self.status_text:
            tree.root.add_leaf(self.status_text)

        for story in self.stories:
            score = story.score or 0
            label = Text(f"{story.title} ({score})", style=HEADLINE_STYLE)
            node = tree.root.add(
                label,
                data={
                    "type": "story",
                    "story": story,
                    "loaded": False,
                    "loading": False,
                },
            )
            self.story_nodes[story.id] = node

        yield tree
        yield Footer()

    def action_toggle_expand(self) -> None:
        tree = self._tree
        if not tree:
            return

        node = tree.cursor_node
        if not node:
            return

        if node.is_expanded:
            node.collapse()
        else:
            node.expand()

    async def action_toggle_bookmark(self) -> None:
        story = self._current_story()
        if not story:
            return
        summary_text = ""
        try:
            summary = await self._get_story_summary(story)
        except LLMError as err:
            self.log(f"Bookmark summary failed for {story.id}: {err}")
            summary = None
        except Exception as err:  # pragma: no cover - defensive logging
            self.log(f"Unexpected bookmark error for {story.id}: {err}")
            summary = None
        if summary:
            summary_text = self._format_summary_text(summary)

        self.bookmarks.toggle_story(story, summary_text)
        self.bell()

    def action_collapse_node(self) -> None:
        tree = self._tree
        if not tree:
            return
        node = tree.cursor_node
        if not node:
            return

        if node.is_expanded:
            node.collapse()
            return

        parent = node.parent
        if not parent:
            return

        try:
            tree.select_node(parent.id)
        except Exception:
            pass

        parent.collapse()

    def action_quit_app(self) -> None:
        self.exit()

    @on(Tree.NodeExpanded)
    async def handle_node_expanded(self, event: Tree.NodeExpanded) -> None:
        node = event.node
        data = node.data or {}
        node_type = data.get("type")

        if node_type == "story":
            if data.get("loaded") or data.get("loading"):
                return
            data["loading"] = True
            self._start_task(self._load_story_node(node, data))

        if node_type == "comments":
            if data.get("loaded") or data.get("loading"):
                return
            data["loading"] = True
            self._start_task(self._load_comments_node(node, data))

    def _current_story(self) -> Optional[StoryItem]:
        tree = self._tree
        if not tree:
            return None

        node = tree.cursor_node
        while node:
            data = node.data or {}
            story = data.get("story")
            if story:
                return story
            node = node.parent
        return None

    async def _populate_story_node(self, node: TreeNode, story: StoryItem) -> None:
        for child in list(node.children):
            child.remove()

        loading = node.add_leaf("Summarising story...")
        try:
            summary = await self._get_story_summary(story)
        except LLMError as err:
            loading.remove()
            node.add_leaf(f"Failed to summarise story: {err}")
            return

        loading.remove()

        if not summary.sections:
            node.add_leaf("No summary available.")
            return

        for section in summary.sections:
            heading = section.heading or f"{story.title} – Key points"
            heading_text = Text(heading, style=SUMMARY_HEADING_STYLE)
            parent = node.add(heading_text)
            for bullet in section.bullets:
                parent.add_leaf(Text(bullet, style=SUMMARY_BULLET_STYLE))

        if summary.link:
            node.add_leaf(f"Link: {summary.link}")

        comment_data = {
            "type": "comments",
            "story": story,
            "loaded": False,
            "loading": False,
        }
        comment_node = node.add("Comments (expand to load)", data=comment_data)
        if comment_node is not None:
            comment_data["loading"] = True
            self._start_task(self._load_comments_node(comment_node, comment_data))

    async def _populate_comments_node(self, node: TreeNode, story: StoryItem) -> None:
        for child in list(node.children):
            child.remove()

        loading = node.add_leaf("Summarising comments...")
        try:
            summaries = await self._get_comment_summaries(story)
        except LLMError as err:
            loading.remove()
            node.add_leaf(f"Failed to summarise comments: {err}")
            return

        loading.remove()

        if not summaries:
            node.add_leaf("No comment summaries available.")
            return

        for idx, summary in enumerate(summaries, start=1):
            heading = summary.heading or f"{story.title} – Comment summary {idx}"
            heading_text = Text(heading, style=COMMENT_HEADING_STYLE)
            comment_node = node.add(heading_text)
            for bullet in summary.bullets:
                comment_node.add_leaf(Text(bullet, style=COMMENT_TEXT_STYLE))

    def _start_task(self, coro: Awaitable[None]) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)

        def _cleanup(done: asyncio.Task) -> None:
            self._tasks.discard(done)
            try:
                done.result()
            except asyncio.CancelledError:
                return
            except Exception as err:  # pragma: no cover - logged for visibility
                self.log(f"Background task failed: {err}")

        task.add_done_callback(_cleanup)

    async def _load_story_node(self, node: TreeNode, data: Dict[str, object]) -> None:
        try:
            story = data["story"]
            await self._populate_story_node(node, story)
        finally:
            data["loaded"] = True
            data["loading"] = False

    async def _load_comments_node(self, node: TreeNode, data: Dict[str, object]) -> None:
        try:
            story = data["story"]
            await self._populate_comments_node(node, story)
        finally:
            data["loaded"] = True
            data["loading"] = False

    async def _get_story_summary(self, story: StoryItem) -> StorySummary:
        cached = self.story_summaries.get(story.id)
        if cached:
            return cached

        text = await self._ensure_story_text(story)
        summary = await asyncio.to_thread(
            self.llm.summarize_story,
            self.cfg.interests_text,
            self.cfg.summary_text,
            story,
            text,
        )
        self.story_summaries[story.id] = summary
        return summary

    async def _get_comment_summaries(self, story: StoryItem) -> List[CommentSummary]:
        cached = self.story_comments.get(story.id)
        if cached is not None:
            return cached

        comment_ids = story.kids[: self.cfg.comment_limit]
        summaries: List[CommentSummary] = []

        for cid in comment_ids:
            try:
                comment = await asyncio.to_thread(self.service.fetch_comment, cid)
            except Exception:
                continue

            try:
                summary = await asyncio.to_thread(
                    self.llm.summarize_comment,
                    self.cfg.summary_text,
                    story,
                    comment,
                )
            except LLMError:
                continue
            summaries.append(summary)

        self.story_comments[story.id] = summaries
        return summaries

    def _format_summary_text(self, summary: StorySummary) -> str:
        lines: List[str] = []
        for section in summary.sections:
            heading = (section.heading or "").strip()
            if heading:
                lines.append(heading)
            for bullet in section.bullets:
                bullet_text = bullet.strip()
                if bullet_text:
                    lines.append(f"- {bullet_text}")
            lines.append("")
        if summary.link:
            lines.append(f"Link: {summary.link}")
        while lines and not lines[-1].strip():
            lines.pop()
        return "\n".join(lines)

    async def _preload_summaries(self) -> None:
        for story in self.stories:
            if story.id in self.story_summaries:
                continue
            try:
                await self._get_story_summary(story)
            except LLMError as err:
                self.log(f"Failed to preload summary for {story.id}: {err}")
            except Exception as err:  # pragma: no cover - defensive logging
                self.log(f"Unexpected preload error for {story.id}: {err}")

    async def _ensure_story_text(self, story: StoryItem) -> str:
        if story.id not in self.story_texts:
            fetched = await asyncio.to_thread(self.service.fetch_article_text, story)
            self.story_texts[story.id] = fetched
        return self.story_texts.get(story.id) or ""
