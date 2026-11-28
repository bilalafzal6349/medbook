"""Load backend/.env into os.environ (no extra package needed). Imported first by main.py and the scripts.

    backend/.env   (git-ignored, never commit it)
        ANTHROPIC_API_KEY=sk-ant-...

Variables already set in the shell win over the file. MEDBOOK_NO_DOTENV=1 skips the file (the tests set it).
"""
import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent / ".env"


def load(path=ENV_FILE):
    if os.environ.get("MEDBOOK_NO_DOTENV") == "1" or not path.exists():
        return []
    loaded = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        v = v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v
            loaded.append(k)
    return loaded


LOADED = load()
