from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

import yaml


APP_HOME = Path.home() / ".hn"
CONFIG_PATH = APP_HOME / "config.yml"
INTERESTS_PATH = APP_HOME / "interests.md"
SUMMARY_PATH = APP_HOME / "summary.md"
BOOKMARKS_PATH = APP_HOME / "bookmarks.yml"
ENV_PATH = APP_HOME / ".env"


DEFAULT_CONFIG = {
    "provider": "openai",
    "openai_model": "gpt-4o-mini",
    "gemini_model": "gemini-1.5-flash",
    "headline_limit": 20,
    "comment_limit": 5,
    "min_score": 0,
    "lazy_loading": False,
}

DEFAULT_INTERESTS = (
    "# HN Interests\n"
    "Summaries should focus on software engineering productivity, developer tooling, and applied AI.\n"
)

DEFAULT_SUMMARY = (
    "# Summary Instructions\n"
    "## Story summaries\n"
    "- Break each story into 1-3 thematic sections with descriptive headings (e.g. Why it matters, How it works).\n"
    "- Use as many bullets as needed under a heading; never split a section purely to satisfy a bullet quota.\n"
    "- Headings must describe what the bullets cover rather than generic labels like Summary 1.\n"
    "- Cover motivation, mechanics, implications, and suggested next steps when relevant.\n"
    "## Comment summaries\n"
    "- Start with a one-line heading that captures the key takeaway in plain English.\n"
    "- Capture the commenter's main argument, supporting evidence, and any calls to action in concise bullets.\n"
)


@dataclass
class AppConfig:
    provider: str
    openai_model: str
    gemini_model: str
    headline_limit: int
    comment_limit: int
    min_score: int
    lazy_loading: bool
    app_home: Path
    config_path: Path
    interests_path: Path
    bookmarks_path: Path
    env_path: Path
    interests_text: str
    summary_path: Path
    summary_text: str


def ensure_app_home() -> None:
    APP_HOME.mkdir(parents=True, exist_ok=True)

    if not CONFIG_PATH.exists():
        data = yaml.safe_dump(DEFAULT_CONFIG)
        CONFIG_PATH.write_text(data)

    if not INTERESTS_PATH.exists():
        INTERESTS_PATH.write_text(DEFAULT_INTERESTS)

    if not SUMMARY_PATH.exists():
        SUMMARY_PATH.write_text(DEFAULT_SUMMARY)

    if not BOOKMARKS_PATH.exists():
        BOOKMARKS_PATH.write_text("[]\n")


def load_config() -> AppConfig:
    ensure_app_home()

    cfg_data = _read_yaml(CONFIG_PATH)
    interests_text = INTERESTS_PATH.read_text().strip()
    summary_text = SUMMARY_PATH.read_text().strip()

    provider = str(cfg_data.get("provider") or DEFAULT_CONFIG["provider"]).lower()
    openai_model = str(cfg_data.get("openai_model") or DEFAULT_CONFIG["openai_model"])
    gemini_model = str(cfg_data.get("gemini_model") or DEFAULT_CONFIG["gemini_model"])
    headline_limit = int(cfg_data.get("headline_limit") or DEFAULT_CONFIG["headline_limit"])
    comment_limit = int(cfg_data.get("comment_limit") or DEFAULT_CONFIG["comment_limit"])
    min_score = int(cfg_data.get("min_score") or DEFAULT_CONFIG["min_score"])
    lazy_loading = bool(
        cfg_data.get("lazy_loading")
        if "lazy_loading" in cfg_data
        else DEFAULT_CONFIG["lazy_loading"]
    )

    return AppConfig(
        provider=provider,
        openai_model=openai_model,
        gemini_model=gemini_model,
        headline_limit=headline_limit,
        comment_limit=comment_limit,
        min_score=min_score,
        lazy_loading=lazy_loading,
        app_home=APP_HOME,
        config_path=CONFIG_PATH,
        interests_path=INTERESTS_PATH,
        summary_path=SUMMARY_PATH,
        bookmarks_path=BOOKMARKS_PATH,
        env_path=ENV_PATH,
        interests_text=interests_text,
        summary_text=summary_text,
    )


def _read_yaml(path: Path) -> Dict[str, Any]:
    text = path.read_text()
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        return {}
    return data
