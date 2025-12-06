from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Tuple


SETTINGS_FILE = Path("settings.json")


def load_last_paths() -> Tuple[Optional[str], Optional[str]]:
    if not SETTINGS_FILE.exists():
        return None, None
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data.get("source"), data.get("destination")
    except Exception:
        return None, None


def save_last_paths(source: Optional[str], destination: Optional[str]) -> None:
    payload = {"source": source, "destination": destination}
    try:
        SETTINGS_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception:
        # Non-fatal: ignore persistence issues
        pass



