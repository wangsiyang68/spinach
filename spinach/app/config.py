from __future__ import annotations
import os
from pathlib import Path
from dotenv import load_dotenv

# Always load from the repo root, regardless of where uvicorn is started from
_ENV_FILE = Path(__file__).parent.parent / ".env"
load_dotenv(_ENV_FILE)

OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "")
# Keep these as fallbacks; if unset they default to the OpenRouter key
ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "") or OPENROUTER_API_KEY
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "") or OPENROUTER_API_KEY

AGENT_MODEL: str = os.getenv("AGENT_MODEL", "gpt-4o-mini")
JUDGE_MODEL: str = os.getenv("JUDGE_MODEL", "claude-3-haiku-20240307")
MAX_JUDGE_WORKERS: int = int(os.getenv("MAX_JUDGE_WORKERS", "6"))
DB_PATH: str = os.getenv("DB_PATH", "spinach.db")
