"""Keys come from .env in this folder or the one above it. They are never printed or stored anywhere else."""
from __future__ import annotations

import os
import warnings
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
for place in (ROOT / ".env", ROOT.parent / ".env"):
    if place.exists():
        load_dotenv(place)
        break

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
warnings.filterwarnings("ignore", "Sampling parameters .* are not supported when reasoning")  # the library leaves the temperature out for a model that takes none, and would say so at every request
BASE_URL = os.getenv("PUTRIGHT_BASE_URL", "https://api.prod.adaptionlabs.ai/api/v1")
MODEL = os.getenv("PUTRIGHT_MODEL", "deepseek-v4.1-flash-1017")
OUR_REVIEWER = "glm-5.3-flash"  # the second model that every measured result was made with
REVIEWER = os.getenv("PUTRIGHT_REVIEWER", OUR_REVIEWER)


def check_proxies() -> None:
    """Asked at the start, because a slip in it would otherwise show only when the first visitor asks something."""
    said = os.getenv("PUTRIGHT_PROXIES", "").strip()
    if said and not said.isdecimal():
        raise SystemExit("PUTRIGHT_PROXIES has to be a number: how many proxies stand between a visitor and this program. Leave it out if there is none.")


class NoKey(RuntimeError):
    pass


def at_openai() -> bool:
    """Is it OpenAI itself, or one of its regions such as eu.api.openai.com? Other providers copy its older form of request, the chat completions, and OpenAI's own newer models take no tools there while they think."""
    return f".{urlsplit(BASE_URL).hostname}".endswith(".api.openai.com")


def model(name: str = ""):
    """The chat model behind both agents. No private value reaches it: see mask.py."""
    import httpx
    from openai import AsyncOpenAI
    from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModel
    from pydantic_ai.providers.openai import OpenAIProvider

    from .mask import MaskedModel
    from .pace import PacedClient

    key = os.getenv("ADAPTION_API_KEY")  # no other name is tried: a key of another provider must never reach this address
    if not key:
        raise NoKey("No model key. Copy .env.example to .env and set ADAPTION_API_KEY.")
    for other in ("OPENAI_ORG_ID", "OPENAI_PROJECT_ID", "OPENAI_CUSTOM_HEADERS"):  # the client would add what the shell holds for OpenAI, even a key, whatever the address is
        os.environ.pop(other, None)
    client = AsyncOpenAI(api_key=key, base_url=BASE_URL, max_retries=1, http_client=PacedClient(timeout=httpx.Timeout(120)))
    provider = OpenAIProvider(openai_client=client)
    if at_openai():
        return MaskedModel(OpenAIResponsesModel(name or MODEL, provider=provider, settings={"openai_store": False}))  # else OpenAI also keeps every request, with what customers wrote, to be looked up later
    return MaskedModel(OpenAIChatModel(name or MODEL, provider=provider))
