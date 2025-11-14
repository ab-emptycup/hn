from __future__ import annotations

import os
from pathlib import Path
from typing import Dict


def load_env(path: Path) -> None:
    if not path.exists():
        return

    text = path.read_text()

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue

        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value

