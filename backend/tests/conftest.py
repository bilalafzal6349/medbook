import os
import sys
import tempfile
from pathlib import Path

# Fixed clock (Monday 23 Nov 2026, 9:00 PKT) and a throwaway database, set before any import.
os.environ["MEDBOOK_NOW"] = "2026-11-23T09:00"
os.environ.pop("DATABASE_URL", None)   # tests always use SQLite and in-memory sessions
os.environ.pop("REDIS_URL", None)
os.environ["MEDBOOK_NO_DOTENV"] = "1"   # never read backend/.env: tests use a scripted LLM and never spend credit
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
os.environ["MEDBOOK_DB"] = str(Path(tempfile.mkdtemp()) / "test.db")
os.environ["MEDBOOK_DISAGREEMENT_LOG"] = str(Path(tempfile.mkdtemp()) / "disagreements.jsonl")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
