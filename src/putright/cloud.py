"""One evaluation by Future AGI's models, asked at its documented address and answered while we wait: POST /sdk/api/v1/new-eval/.

It takes the two keys and no package of theirs. Every way of not getting a verdict is a NotAsked with the reason in words, so nobody can take silence for a yes.
Their free plan allows 300 evaluations an hour. Once a limit is reached, or the keys are refused, nothing is sent again before the time they name.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, replace
from datetime import datetime

import httpx

from .mask import for_a_request

MODEL, PASS = "turing_flash", 0.7
TAKES = {"groundedness": ("input", "output", "context"), "context_adherence": ("output", "context"), "detect_hallucination": ("input", "output", "context"), "context_relevance": ("input", "context")}  # it refuses a field too many
_rest = {"until": 0.0, "why": ""}


class NotAsked(RuntimeError):
    """There is no verdict. The text says why."""


@dataclass(frozen=True)
class Verdict:
    score: float
    why: str
    output: object = None  # as it came
    id: str = ""  # of the evaluation in their dashboard

    @property
    def passed(self) -> bool:
        return self.score >= PASS


def missing_keys() -> list[str]:
    return [name for name in ("FI_API_KEY", "FI_SECRET_KEY") if not os.getenv(name)]


def resting() -> float:
    """For how many seconds nothing is sent, after a limit or a refusal. 0 if it may be asked."""
    return max(0.0, _rest["until"] - time.time())


def ask(name: str, limit: float = 20, **given: str) -> Verdict:
    """name is one of TAKES. limit: seconds to wait for the verdict."""
    if missing := missing_keys():
        raise NotAsked(f"{' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} not set")
    if resting():
        raise NotAsked(_rest["why"])
    base = (os.getenv("FI_BASE_URL") or "https://api.futureagi.com").rstrip("/")
    inputs, mask = for_a_request({field: given[field] for field in TAKES[name]})  # nobody's address or number leaves this computer
    body = {"eval_name": name, "model": MODEL, "inputs": inputs}
    try:
        reply = _post(f"{base}/sdk/api/v1/new-eval/", body, {"X-Api-Key": os.environ["FI_API_KEY"], "X-Secret-Key": os.environ["FI_SECRET_KEY"]}, limit)
    except httpx.TimeoutException:
        raise _pause(60, f"no reply came within {limit:g} seconds") from None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as problem:  # the last two: an address or a key that nobody can send
        raise _pause(60, f"it could not be reached ({type(problem).__name__})") from None
    if reply.status_code == 401:
        raise _pause(3600, "it refused the keys")
    if reply.status_code == 403:  # the keys, or a firewall that dislikes the words of one question. No visitor may switch this check off for an hour
        raise _pause(60, "it refused the request, which may be because of the keys")
    if reply.status_code in (402, 429):
        raise _pause(_wait(reply), "the limit of the plan is reached")
    if reply.status_code != 200:
        raise NotAsked(f"it answered with the error {reply.status_code}")
    verdict = _read(reply)
    return replace(verdict, why=mask.show(verdict.why))  # the desk and the agent read the values again, and not the words that stood for them


def _post(address: str, body: dict, keys: dict[str, str], limit: float) -> httpx.Response:
    """httpx limits the wait for each piece of a reply, so one that drips would hold an answer up for ever. Here all pieces together have the limit."""
    end, pieces = time.monotonic() + limit, []
    with httpx.stream("POST", address, json=body, headers=keys, timeout=httpx.Timeout(limit, connect=5)) as reply:
        for piece in reply.iter_bytes():
            pieces.append(piece)
            if time.monotonic() > end:
                raise httpx.ReadTimeout("it came too slowly")
        return httpx.Response(reply.status_code, headers={k: v for k, v in reply.headers.items() if k == "retry-after"}, content=b"".join(pieces))


def _pause(seconds: float, why: str) -> NotAsked:
    """Later callers are told that nothing was sent for them, and why."""
    until = time.time() + seconds
    _rest.update(until=until, why=f"nothing is sent before {time.strftime('%H:%M', time.localtime(until + 59))}, because {why}")
    return NotAsked(why)


def _wait(reply: httpx.Response) -> float:
    """Until when their limit holds: they name the seconds, or the moment, or neither."""
    try:
        if named := reply.headers.get("retry-after"):
            seconds = float(named)
        else:
            seconds = datetime.fromisoformat(str(reply.json()["reset_at"]).replace("Z", "+00:00")).timestamp() - time.time()
    except (ValueError, KeyError, TypeError, OSError):
        seconds = 600
    return min(max(seconds, 10), 3600)


def _read(reply: httpx.Response) -> Verdict:
    try:
        found = reply.json()["result"][0]
        found = found["evaluations"][0] if "evaluations" in found else found
        output, why = found["output"], str(found.get("reason") or "").strip()
    except (ValueError, KeyError, IndexError, TypeError):
        raise NotAsked("its reply holds no verdict") from None
    if isinstance(output, int | float):
        score = float(output)
    elif str(output).lower().startswith(("pass", "fail")):
        score = float(str(output).lower().startswith("pass"))
    else:  # an evaluation that did not run has no output, and a word nobody knows is no yes and no no
        raise NotAsked(f"it gave no verdict{f': {why[:200]}' if why else ''}")
    return Verdict(score, why, output, str(found.get("eval_id") or ""))
