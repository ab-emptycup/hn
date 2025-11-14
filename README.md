# HN CLI

Single shot TUI for scanning and bookmarking Hacker News.

## Setup

- `python -m venv .venv`
- `source .venv/bin/activate`
- `pip install -e .`
- put API keys in `~/.hn/.env`
  - `OPENAI_API_KEY=...`
  - `GEMINI_API_KEY=...`

## Config

- `~/.hn/config.yml` controls provider and limits
- `~/.hn/interests.md` guides LLM filtering
- `~/.hn/bookmarks.yml` stores saved links

## Run

- `hn` launches the Textual interface
- ENTER loads story summary + link
- RIGHT pulls top root replies
- LEFT hides comment blocks
- SPACE toggles bookmark marker
- ESC quits the session

