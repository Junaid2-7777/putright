"""Run a proof with a real model's replies, without giving the container a network or a key.

The container writes down what the code asks the model. Real replies are fetched out here, put into the next run, and so on until the code asks
nothing new, or has had enough: see ROUNDS and MOST. So the code meets real replies while it stays sealed,
and the recording can be played again at any time for free.
"""
from __future__ import annotations

import asyncio
import json
import os

import httpx

from .lab import Lab, LabError
from .mask import for_a_request
from .pace import PacedClient
from .settings import BASE_URL, MODEL, at_openai
from .tracing import span

LONGEST = 60_000  # letters of one request
ROUNDS, MOST = 5, 20  # a proof is a short example, not a job. What it asks beyond this gets the fixed reply


async def real_reply(request: dict, web: httpx.AsyncClient) -> dict | None:
    """One reply from a real model, in the shape the lab plays back. None if it could not be had."""
    # The code in the lab writes these requests, so it may choose what is asked. Which model answers, and how much is spent, it may not.
    asked = {k: request[k] for k in ("messages", "tools", "tool_choice", "response_format") if k in request}
    if not isinstance(asked.get("messages"), list) or len(json.dumps(asked)) > LONGEST:
        return None
    asked, mask = for_a_request(asked)  # an address from the question may stand in the code, and so in what the code asks
    how = {"max_completion_tokens": 3000, "store": False} if at_openai() else {"temperature": 0, "max_tokens": 3000}  # OpenAI's models that think refuse the other two
    body = {"model": MODEL, **how, **asked}
    if schema := ((body.get("response_format") or {}).get("json_schema") or {}).get("schema"):  # not every provider keeps to a schema by itself
        body["response_format"] = {"type": "json_object"}
        body["messages"] = [*body["messages"], {"role": "user", "content": f"Reply with one JSON object that fits this schema, and nothing else:\n{json.dumps(schema)[:6000]}"}]
    try:
        found = await web.post(f"{BASE_URL}/chat/completions", json=body)
        said = found.raise_for_status().json()["choices"][0]["message"]
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return None
    calls = [{"id": c.get("id") or f"real_{i}", "type": "function", "function": {"name": c["function"]["name"], "arguments": mask.show(c["function"]["arguments"], in_json=True)}} for i, c in enumerate(said.get("tool_calls") or [])]
    content = mask.show(said["content"]) if isinstance(said.get("content"), str) else said.get("content")
    if not calls and not content:
        return None
    return {"role": "assistant", "content": content} | ({"tool_calls": calls} if calls else {})


class Rehearsal:
    """Called by the gate, which runs in a thread. The replies are fetched on the program's own event loop, so the rate limit holds."""

    def __init__(self, lab: Lab, loop: asyncio.AbstractEventLoop):
        self.lab, self.loop, self.tape = lab, loop, {}

    async def _fetch(self, asked: list[dict]) -> None:
        key = os.getenv("ADAPTION_API_KEY") or ""
        async with PacedClient(timeout=httpx.Timeout(90), headers={"authorization": f"Bearer {key}"}) as web:
            replies = await asyncio.gather(*(real_reply(a, web) for a in asked))
        self.tape |= {a["key"]: r for a, r in zip(asked, replies, strict=True) if r}

    def __call__(self, program: str, first: dict, span_of_code: tuple[int, int] | None = None) -> dict | None:
        """The same program again, with real replies. None if no real reply could be had: then only the stand-in run counts."""
        result, tried = first, set()
        with span("run with real replies", "TOOL", {"requests": len(first["asked"])}) as s:
            for _ in range(ROUNDS):
                new = [a for a in result["asked"] if a["key"] not in tried][: MOST - len(self.tape)]
                if not new:
                    break
                tried |= {a["key"] for a in new}
                asyncio.run_coroutine_threadsafe(self._fetch(new), self.loop).result(timeout=400)
                if not any(a["key"] in self.tape for a in new):
                    break
                try:
                    result = self.lab.run(program, stub=True, replies=self.tape, span=span_of_code)
                except LabError as slow:  # real replies are longer, so a long job can run out of time. That says nothing about the code
                    s.output(f"the lab could not finish: {slow}", ok=False)
                    return None
            s.output({"ok": result["ok"], "real_replies": result["real_replies"], "stand_in_replies": result["stand_in_replies"], "printed": result["printed"][-1500:]}, ok=result["ok"])
        return result if result["real_replies"] else None
