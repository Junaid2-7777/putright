"""A provider that is played, so that a measuring script can be rehearsed from end to end without a key.

It sits where the network would be. So everything before it is the real program: the agents, the gate, the masking, the traces with their tokens. Nothing can leave this computer.
Its answers are simple. The page agent repeats the line that fits best, and now and then it says that the pages leave it open. The second model agrees, and now and then it objects.
What it does depends on the words it gets and on how often it got them, so two runs differ a little, as with a real model, and a rehearsal can be repeated.
"""
import hashlib
import itertools
import json
import os
import re
import time
from collections import Counter

import httpx

PLAYED = "Played."  # the reason of a played verdict
LINE = re.compile(r"^\[(\d+)\] \([^)]*\) (.+)$", re.M)
_seen: Counter = Counter()
_number = itertools.count(1)


def play() -> None:
    """Every request of this program to a model or to Future AGI's evaluations is answered here from now on."""
    from putright import cloud, evals, pace  # this reads .env, so the keys go after it

    for name in ("FI_API_KEY", "FI_SECRET_KEY", "TRAJECTDB_URL"):
        os.environ.pop(name, None)
    os.environ["ADAPTION_API_KEY"], os.environ["FI_BASE_URL"] = "played", "http://127.0.0.1:9"  # nobody answers there, if something still asks the real way
    pace.PacedClient = Played
    cloud.resting = lambda: 0.0
    for place in (cloud, evals):  # evals.py has names of its own for the two
        place.missing_keys, place.ask = (lambda: []), verdict


class Played(httpx.AsyncClient):
    """Stands in for the client that waits for the provider's limits. This one has none."""

    def __init__(self, **_):
        super().__init__(transport=httpx.MockTransport(reply))


def verdict(name: str, limit: float = 20, **given: str):
    from putright.cloud import Verdict

    passed = _chance("cloud", name, given["output"]) > 0.1
    return Verdict(1.0 if passed else 0.0, PLAYED, "Passed" if passed else "Failed")


def _chance(*words: str) -> float:
    """From 0 to 1, fixed by the words and by how often they came."""
    key = "\n".join(words)
    _seen[key] += 1
    return int(hashlib.sha256(f"{_seen[key]}\n{key}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def reply(request: httpx.Request) -> httpx.Response:
    asked = json.loads(request.content)
    told = "\n\n".join(_text(m.get("content")) for m in asked["messages"])
    tools = {t["function"]["name"]: t["function"]["parameters"] for t in asked.get("tools", [])}
    message: dict = {"role": "assistant", "content": None}
    if tools:
        calls = _agent(asked, told) if "stated" in tools else [_first(tools, told)]
        message["tool_calls"] = [{"id": f"call-{next(_number)}", "type": "function", "function": {"name": name, "arguments": json.dumps(given)}} for name, given in calls]
    else:
        message["content"] = "Played."
    used = {"prompt_tokens": len(request.content) // 4, "completion_tokens": len(json.dumps(message)) // 4}
    return httpx.Response(200, json={
        "id": f"played-{next(_number)}", "object": "chat.completion", "created": int(time.time()), "model": asked["model"], "usage": used | {"total_tokens": sum(used.values())},
        "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if tools else "stop"}]})  # fmt: skip


def _text(content: object) -> str:
    return content if isinstance(content, str) else "\n".join(p.get("text", "") for p in content or [] if isinstance(p, dict))


def _agent(asked: dict, told: str) -> list[tuple[str, dict]]:
    """The page agent: name one point and search once, then repeat the line that fits best. After a refusal it gives up."""
    question = re.search(r"<question>\n(.*?)\n</question>", told, re.S)
    about = question[1] if question else told
    turns = sum(m["role"] == "assistant" for m in asked["messages"])
    if not turns:
        return [("plan", {"points": [about[:100]]}), ("search", {"words": about[:200]})]
    lines = LINE.findall(told)  # those of the prompt too, because a search does not repeat them
    if turns > 1 or not lines or _chance("agent", told[:4000]) < 0.2:
        return [("cannot_say", {"off_topic": False, "reason": "Played: the pages leave this open."})]
    number, text = _best(lines, about)
    return [("stated", {"answer": text, "because": [int(number)], "changed": "The page says something else now." if "<old_answer>" in told else "", "settles": [{"point": 1, "by": [int(number)]}]})]


def _best(lines: list[tuple[str, str]], about: str) -> tuple[str, str] | None:
    """The line that shares the most words with a text."""
    wanted = set(re.findall(r"\w{3,}", about.lower()))
    return max(lines, key=lambda line: len(wanted & set(re.findall(r"\w{3,}", line[1].lower()))), default=None)


def _first(tools: dict[str, dict], told: str) -> tuple[str, dict]:
    """Every other question to a model asks for one result of a fixed shape."""
    name, shape = next(iter(tools.items()))
    fields = shape.get("properties", {})
    if "everything_is_said" in fields:  # which lines does an old answer stand on?
        answer = re.search(r"<answer>\n(.*?)\n</answer>", told, re.S)
        best = _best(LINE.findall(told), answer[1] if answer else "")
        return name, {"because": [int(best[0])] if best else [], "against": [], "problem": "", "everything_is_said": True}
    if {"supported", "answers_it"} <= set(fields):  # the second model
        objects = _chance("second", told) < 0.1
        return name, {"supported": not objects, "problem": "Played: a condition is missing." if objects else "", "contradiction": "", "answers_it": True}
    if "correct_it" in fields:  # the plain request of measure_baseline.py, which gets the whole page
        old = re.search(r"<old_answer.*?>\n(.*?)\n</old_answer>", told, re.S)
        best, luck = _best([("", line) for line in told.partition("<pages_today")[2].splitlines()], old[1] if old else ""), _chance("plain", told[:4000])
        return name, {"correct_it": luck < 0.5, "new_answer": best[1] if best and luck < 0.4 else "", "a_person_should_look": luck > 0.9}
    return name, _filled(shape, shape.get("$defs", {}))


def _filled(shape: dict, known: dict) -> object:
    """The plainest value that fits a shape."""
    if "$ref" in shape:
        return _filled(known[shape["$ref"].rsplit("/", 1)[-1]], known)
    if options := shape.get("anyOf"):
        return _filled(options[0], known)
    if "enum" in shape or "const" in shape:
        return shape.get("const", (shape.get("enum") or [None])[0])
    kind = shape.get("type")
    if kind == "object":
        return {name: _filled(part, known) for name, part in shape.get("properties", {}).items()}
    if kind == "array":
        return [_filled(shape["items"], known)] * shape.get("minItems", 0)
    return {"string": "Played.", "boolean": True, "integer": 1, "number": 1.0}.get(kind)


if __name__ == "__main__":  # python scripts/stand_in.py serve ...: the program itself, with a played provider
    from putright.cli import main

    play()
    main()
