"""Keys come from .env in this folder or the one above it. They are never printed or stored anywhere else."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
for place in (ROOT / ".env", ROOT.parent / ".env"):
    if place.exists():
        load_dotenv(place)
        break

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
BASE_URL = os.getenv("PUTRIGHT_BASE_URL", "https://api.prod.adaptionlabs.ai/api/v1")
MODEL = os.getenv("PUTRIGHT_MODEL", "deepseek-v4.1-flash-1017")
REVIEWER = os.getenv("PUTRIGHT_REVIEWER", "glm-5.3-flash")


def model(name: str = ""):
    """The chat model behind both agents."""
    import httpx
    from openai import AsyncOpenAI
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    from .pace import PacedClient

    key = os.getenv("ADAPTION_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("No model key. Copy .env.example to .env and set ADAPTION_API_KEY.")
    client = AsyncOpenAI(api_key=key, base_url=BASE_URL, max_retries=1, http_client=PacedClient(timeout=httpx.Timeout(120)))
    return OpenAIChatModel(name or MODEL, provider=OpenAIProvider(openai_client=client))
