"""Keys and settings come from the shell first, and then from .env in this folder. The one in the folder above is read only if there is none here.
The key of a provider is never printed or stored anywhere else. Those of the desk and of the bot are: the start prints them, and the ledger keeps them."""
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


def fault(problem: BaseException, who: str = "it") -> str:
    """What the provider did, in plain words for the operator, or "" if this is no fault of a provider. Its own text is left out: it may repeat a part of the key."""
    import httpx
    from pydantic_ai import exceptions

    code, its = getattr(problem, "status_code", None), "its" if who == "it" else f"{who}'s"
    known = {401: f"{who} does not accept the key", 402: "the account has no credit left", 403: f"{who} does not allow this with this key", 404: f"{who} does not know this model", 408: f"{who} took too long", 429: f"{its} limit is used up"}
    if isinstance(problem, NoKey):
        return "no key is set"
    if isinstance(problem, exceptions.ModelQuotaExceededError):  # OpenAI says it with the status of a limit
        return known[402]
    if code:
        return known.get(code) or (f"{its} server failed" if code >= 500 else f"{who} refused the request")
    if isinstance(problem, exceptions.ModelRequestRejectedError):  # often by the library, before anything was sent
        return "the model does not take such a request"
    if isinstance(problem, (exceptions.ModelTimeoutError, httpx.TimeoutException, TimeoutError)):
        return known[408]
    return f"there is no connection to {who}" if isinstance(problem, (exceptions.ModelAPIError, httpx.HTTPError, OSError)) else ""


def failure(problem: BaseException, who: str = "it") -> str:
    """The same with the status, or the name of the error, to look it up."""
    code = getattr(problem, "status_code", None)
    return f"{fault(problem, who) or 'something went wrong'} ({f'status {code}' if code else type(problem).__name__})"


def at_openai() -> bool:
    """Is it OpenAI itself, or one of its regions such as eu.api.openai.com? Other providers copy its older form of request, the chat completions, and OpenAI's own newer models take no tools there while they think."""
    return f".{urlsplit(BASE_URL).hostname}".endswith(".api.openai.com")


def model(name: str = ""):
    """The chat model behind both agents. Of what people wrote, e-mail addresses, phone numbers, keys and the like do not reach it. A name does: see mask.py."""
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
