"""A pretend model provider on the container's own loopback address, so code that calls OpenAI can run with no network and no key.

It asks for each offered tool once, then gives a fixed reply. It proves that code runs and is wired up. It says nothing about
how good a real model's answer would be.
"""
import base64
import hashlib
import json
import os
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CALLS = []
SAMPLE = {"string": "test", "integer": 1, "number": 1.0, "boolean": True, "array": [], "object": {}}


def arguments(schema):
    props = schema.get("properties", {})
    return {k: SAMPLE.get(props.get(k, {}).get("type", "string"), "test") for k in schema.get("required", list(props))}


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
    text = json.dumps(messages)
    if "Thought:" in text and "Action:" in text:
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
