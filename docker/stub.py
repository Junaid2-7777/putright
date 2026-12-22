"""A pretend model provider on the container's own loopback address, so code that calls OpenAI can run with no network and no key.

It asks for each offered tool once, then gives a fixed reply. It proves that code runs and is wired up. It says nothing about
how good a real model's answer would be.
"""
import base64
import hashlib
import json
import os
import re
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CALLS = []
SAMPLE = {"string": "test", "integer": 1, "number": 1.0, "boolean": True, "array": [], "object": {}}


def sample(schema, named):
    """A value that fits the schema."""
    if "$ref" in schema:
        schema = named.get(schema["$ref"].split("/")[-1], {})
    if schema.get("enum"):
        return schema["enum"][0]
    if schema.get("properties"):
        return arguments(schema, named)
    return SAMPLE.get(schema.get("type", "string"), "test") if isinstance(schema.get("type", "string"), str) else "test"


def arguments(schema, named=None):
    props, named = schema.get("properties", {}), schema.get("$defs") or named or {}
    return {k: sample(props.get(k, {}), named) for k in schema.get("required", list(props))}


def words(messages):
    parts = [m.get("content") or "" for m in messages]
    return "\n".join(p if isinstance(p, str) else "\n".join(x.get("text") or "" for x in p if isinstance(x, dict)) for p in parts)


def asked_schema(text):
    """The JSON schema an output parser wrote into the prompt. The last one counts, because an example often comes first."""
    if "schema" not in text.lower() or "Thought:" in text:
        return None
    found, at = None, text.find("{")
    while at != -1:
        try:
            value, end = json.JSONDecoder().raw_decode(text, at)
        except ValueError:
            value, end = None, at + 1
        if isinstance(value, dict) and isinstance(value.get("properties"), dict):
            found = value
        at = text.find("{", end)
    if not found and "{{" in text:  # LlamaIndex leaves the braces doubled
        return asked_schema(text.replace("{{", "{").replace("}}", "}"))
    return found


def vector(text, size):
    seed = hashlib.sha256(json.dumps(text).encode()).digest()
    return [(seed[i % 32] - 127.5) / 128 for i in range(size)]


def reply(body):
    tools, messages = body.get("tools") or [], body.get("messages") or []
    used = {c["function"]["name"] for m in messages for c in (m.get("tool_calls") or [])}
    for tool in tools:
        spec = tool.get("function", tool)
        if spec["name"] not in used:
            call = {"index": 0, "id": f"call_{len(CALLS)}", "type": "function", "function": {"name": spec["name"], "arguments": json.dumps(arguments(spec.get("parameters", {})))}}
            return {"role": "assistant", "content": None, "tool_calls": [call]}, "tool_calls"
    wanted = body.get("response_format") or {}
    if wanted.get("type") == "json_schema":
        return {"role": "assistant", "content": json.dumps(arguments(wanted["json_schema"].get("schema", {})))}, "stop"
    if schema := asked_schema(words(messages)):
        return {"role": "assistant", "content": json.dumps(arguments(schema))}, "stop"
    text = json.dumps(messages)
    if "action_input" in text:  # LangChain's JSON protocol
        tool = re.search(r"(?:one of|names?)(?::|\s|\\n)*\[?([\w-]+)", text)
        step = {"action": tool[1], "action_input": "test"} if tool and "TOOL RESPONSE" not in text and "Observation:" not in text else {"action": "Final Answer", "action_input": "stub reply"}
        return {"role": "assistant", "content": f"```json\n{json.dumps(step)}\n```"}, "stop"
    if "Thought:" in text and "Final Answer:" in text:
        tool = re.search(r"one of \[([\w-]+)", text)  # LangChain's text protocol: use the first tool once, then finish
        if tool and "Action Input: test" not in text:
            return {"role": "assistant", "content": f"Thought: I should use a tool\nAction: {tool[1]}\nAction Input: test"}, "stop"
        return {"role": "assistant", "content": "Thought: I now know the final answer\nFinal Answer: stub reply"}, "stop"
    if "Thought:" in text and "Action:" in text:  # LlamaIndex's text protocol: use the first tool once, then answer
        prompt, spoken = words(messages), words([m for m in messages if m.get("role") not in ("system", "developer")])
        tool, args = re.search(r"Tool Name: *(\S+)", prompt), re.search(r"Tool Args: *(?=\{)", prompt)
        if tool and args and "Observation:" not in spoken:
            step = json.dumps(arguments(json.JSONDecoder().raw_decode(prompt, args.end())[0]))
            return {"role": "assistant", "content": f"Thought: I need to use a tool to help me answer the question.\nAction: {tool[1]}\nAction Input: {step}"}, "stop"
        return {"role": "assistant", "content": "Thought: I can answer without using any more tools.\nAnswer: stub reply"}, "stop"
    return {"role": "assistant", "content": "stub reply"}, "stop"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def send(self, data, kind="application/json"):
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        CALLS.append(self.path)
        base = {"id": "stub", "created": 1, "model": body.get("model", "stub")}
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        if self.path.endswith("/embeddings"):
            texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
            rows = [vector(t, body.get("dimensions") or 1536) for t in texts]
            if body.get("encoding_format") == "base64":
                rows = [base64.b64encode(struct.pack(f"<{len(r)}f", *r)).decode() for r in rows]
            data = [{"object": "embedding", "index": i, "embedding": r} for i, r in enumerate(rows)]
            return self.send(json.dumps({**base, "object": "list", "data": data, "usage": usage}).encode())
        if self.path.endswith("/completions") and "messages" not in body:  # the older endpoint, which takes a prompt
            prompts = body.get("prompt") if isinstance(body.get("prompt"), list) else [body.get("prompt")]
            texts = [reply({"messages": [{"role": "user", "content": p}]})[0]["content"] for p in prompts]
            choices = [{"index": i, "text": t, "logprobs": None, "finish_reason": "stop"} for i, t in enumerate(texts)]
            data = json.dumps({**base, "object": "text_completion", "choices": choices, "usage": usage})
            return self.send(f"data: {data}\n\ndata: [DONE]\n\n".encode(), "text/event-stream") if body.get("stream") else self.send(data.encode())
        message, why = reply(body)
        if not body.get("stream"):
            choice = {"index": 0, "message": message, "finish_reason": why}
            return self.send(json.dumps({**base, "object": "chat.completion", "choices": [choice], "usage": usage}).encode())
        parts = [{"index": 0, "delta": message, "finish_reason": None}, {"index": 0, "delta": {}, "finish_reason": why}]
        events = [f"data: {json.dumps({**base, 'object': 'chat.completion.chunk', 'choices': [p]})}\n\n" for p in parts]
        self.send(("".join(events) + "data: [DONE]\n\n").encode(), "text/event-stream")


def start():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    os.environ.update(OPENAI_API_KEY="stub-not-a-key", OPENAI_BASE_URL=url, OPENAI_API_BASE=url)
