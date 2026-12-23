"""A pretend model provider on the container's own loopback address, so code that calls a model can run with no network and no key.

It speaks the OpenAI, Anthropic and Ollama protocols. By default it asks for each offered tool once, then gives a fixed reply. If the
job brings recorded replies from a real model, it plays those back instead, and it reports every request it had no recording for.
"""
import ast
import base64
import hashlib
import json
import os
import re
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CALLS = []  # one entry for every request: {"path", "key", "said", "recorded"}
ASKED = {}  # requests without a recorded reply, in the order they came: {key: request}
REPLIES = {}  # recorded replies of a real model: {key: message}
NOISE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{22}|0x[0-9a-f]+|\b(?:stub_)?call_\w+|\d{4}-\d\d-\d\d[T ]\d\d:\d\d[\d:.+Z]*", re.I)
SAMPLE = {"string": "test", "integer": 1, "number": 1.0, "boolean": True, "array": [], "object": {}}


def sample(schema, named, depth=0):
    """A value that fits the schema."""
    if "$ref" in schema:
        schema = named.get(schema["$ref"].split("/")[-1], {})
    if schema.get("enum"):
        return schema["enum"][0]
    if schema.get("properties") and depth < 6:
        return arguments(schema, named, depth)
    if schema.get("type") == "array" and schema.get("items") and depth < 6:
        return [sample(schema["items"], named, depth + 1)]
    return SAMPLE.get(schema.get("type", "string"), "test") if isinstance(schema.get("type", "string"), str) else "test"


def arguments(schema, named=None, depth=0):
    props, named = schema.get("properties", {}), schema.get("$defs") or named or {}
    return {k: sample(props.get(k, {}), named, depth + 1) for k in schema.get("required", list(props))}


def words(messages):
    parts = [m.get("content") or "" for m in messages]
    return "\n".join(p if isinstance(p, str) else "\n".join(x.get("text") or "" for x in p if isinstance(x, dict)) for p in parts)


def objects(text):
    """Every outermost {...} in the text that reads as JSON or as a printed Python dict, with the place where it starts."""
    at = text.find("{")
    while at != -1:
        value, end = None, at + 1
        try:
            value, end = json.JSONDecoder().raw_decode(text, at)
        except ValueError:
            line = text[at:].split("\n", 1)[0]  # ragas prints its schema as a Python dict, on one line
            if line.startswith("{'"):
                try:
                    value, end = ast.literal_eval(line), at + len(line)
                except (ValueError, SyntaxError, MemoryError):
                    pass
        if isinstance(value, dict):
            yield at, value
        at = text.find("{", end)


def plain_text(text):
    """Prompts that want a fixed form in plain text, with no JSON schema to go by. The words are LlamaIndex's and LangChain's own."""
    if re.search(r"syntactically correct [\w{} ]*query", text, re.I) and re.search(r"SQLQuery|Question:", text):
        table = re.search(r"CREATE TABLE [\"`\[]?(\w+)|Table '(\w+)'", text)
        return f"SELECT * FROM {table[1] or table[2]} LIMIT 5" if table else "SELECT 1"
    if "line with only the score" in text:
        return "4.0\nstub reply"
    if re.search(r"choice: 1,\s*reason:|\"choice\": 1", text):
        return '[{"choice": 1, "reason": "stub reply"}]'
    return None


def asked_for(text):
    """What a prompt that wants JSON should get back: its own last worked example, or else a value that fits the schema in it."""
    if "Thought:" in text or not re.search("json|schema", text, re.I):
        return None
    found = list(objects(text))
    examples = [value for at, value in found if re.search(r"\boutput: *$", text[max(0, at - 40) : at], re.I)]
    schemas = [value for _, value in found if isinstance(value.get("properties"), dict)]
    if examples or schemas:
        return examples[-1] if examples else arguments(schemas[-1])  # the last one counts, because a sample schema often comes first
    return asked_for(text.replace("{{", "{").replace("}}", "}")) if "{{" in text else None  # LlamaIndex leaves the braces doubled


def vector(text, size):
    """Texts that share words get similar vectors, so a search in the lab finds the passage that fits, as a real one would."""
    out = [0.0] * size
    for word in re.findall(r"\w+", text.lower()) if isinstance(text, str) else map(str, text):
        spot = int.from_bytes(hashlib.sha256(re.sub(r"(ing|ed|es|s)$", "", word).encode()).digest()[:8], "big")
        out[spot % size] += 1.0 if spot >> 40 & 1 else -1.0
    length = sum(x * x for x in out) ** 0.5
    return [x / length for x in out] if length else [1.0] + [0.0] * (size - 1)


def key(body):
    """The same request gives the same key, even if ids and times in it differ from run to run."""
    said = [[m.get("role"), words([m]), [[c["function"]["name"], c["function"]["arguments"]] for c in m.get("tool_calls") or []]] for m in body.get("messages") or []]
    tools = sorted(t.get("function", t).get("name", "") for t in body.get("tools") or [])
    return hashlib.sha256(NOISE.sub("#", json.dumps([said, tools, bool(body.get("response_format"))])).encode()).hexdigest()[:16]


def respond(body, path):
    """A recorded reply if there is one, else the fixed one. Requests that already hold our own fixed replies are not worth recording."""
    mark, text = key(body), json.dumps(body.get("messages") or [])
    recorded = REPLIES.get(mark)
    CALLS.append({"path": path, "key": mark, "said": words(body.get("messages") or [])[-1500:], "recorded": recorded is not None})
    if recorded is not None:
        return recorded, "tool_calls" if recorded.get("tool_calls") else "stop"
    if "stub reply" not in text and "stub_call_" not in text and len(text) < 60000:
        ASKED.setdefault(mark, {k: body[k] for k in ("messages", "tools", "tool_choice", "response_format") if body.get(k)})
    return reply(body)


def reply(body):
    tools, messages = body.get("tools") or [], body.get("messages") or []
    used = {c["function"]["name"] for m in messages for c in (m.get("tool_calls") or [])}
    for tool in tools:
        spec = tool.get("function", tool)
        if spec["name"] not in used:
            call = {"index": 0, "id": f"stub_call_{len(CALLS)}", "type": "function", "function": {"name": spec["name"], "arguments": json.dumps(arguments(spec.get("parameters", {})))}}
            return {"role": "assistant", "content": None, "tool_calls": [call]}, "tool_calls"
    wanted = body.get("response_format") or {}
    if wanted.get("type") == "json_schema":
        return {"role": "assistant", "content": json.dumps(arguments(wanted["json_schema"].get("schema", {})))}, "stop"
    if (value := plain_text(words(messages))) is not None:
        return {"role": "assistant", "content": value}, "stop"
    if (value := asked_for(words(messages))) is not None:
        return {"role": "assistant", "content": json.dumps(value)}, "stop"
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


# What OpenAI's chat endpoint takes. It turns down anything else, so a made-up option must fail here too.
OPTIONS = set("""messages model audio frequency_penalty function_call functions logit_bias logprobs max_completion_tokens max_tokens metadata modalities moderation n
    parallel_tool_calls prediction presence_penalty prompt_cache_key prompt_cache_retention reasoning_effort response_format safety_identifier seed service_tier
    stop store stream stream_options temperature tool_choice tools top_logprobs top_p user verbosity web_search_options""".split())


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def send(self, data, kind="application/json", status=200):
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # Ollama clients ask which models are there
        self.send(json.dumps({"models": [], "object": "list", "data": []}).encode())

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["content-length"]))
        if len(raw) > 2_000_000:  # no real provider takes this either; it stops a library that repeats an ever longer prompt
            self.send_response(400)
            self.send_header("content-length", "0")
            return self.end_headers()
        body = json.loads(raw)
        self.path = self.path.split("?")[0]
        if self.path.endswith("/messages"):
            return self.anthropic(body)
        if self.path.startswith("/api/"):
            return self.ollama(body)
        base = {"id": "stub", "created": 1, "model": body.get("model", "stub")}
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        if self.path.endswith("/embeddings"):
            CALLS.append({"path": self.path, "key": "", "said": "", "recorded": False})
            texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
            rows = [vector(t, body.get("dimensions") or 1536) for t in texts]
            if body.get("encoding_format") == "base64":
                rows = [base64.b64encode(struct.pack(f"<{len(r)}f", *r)).decode() for r in rows]
            data = [{"object": "embedding", "index": i, "embedding": r} for i, r in enumerate(rows)]
            return self.send(json.dumps({**base, "object": "list", "data": data, "usage": usage}).encode())
        if self.path.endswith("/completions") and "messages" not in body:  # the older endpoint, which takes a prompt
            prompts = body.get("prompt") if isinstance(body.get("prompt"), list) else [body.get("prompt")]
            texts = [respond({"messages": [{"role": "user", "content": p}]}, self.path)[0]["content"] for p in prompts]
            choices = [{"index": i, "text": t, "logprobs": None, "finish_reason": "stop"} for i, t in enumerate(texts)]
            data = json.dumps({**base, "object": "text_completion", "choices": choices, "usage": usage})
            return self.send(f"data: {data}\n\ndata: [DONE]\n\n".encode(), "text/event-stream") if body.get("stream") else self.send(data.encode())
        if self.path.endswith("/responses"):
            return self.newer_openai(body)
        if re.match(r"gpt-|o\d|chatgpt-", str(body.get("model"))) and (unknown := sorted(set(body) - OPTIONS)):
            said = {"message": f"Unrecognized request argument supplied: {unknown[0]}", "type": "invalid_request_error", "param": None, "code": None}
            return self.send(json.dumps({"error": said}).encode(), status=400)
        message, why = respond(body, self.path)
        if not body.get("stream"):
            choices = [{"index": i, "message": message, "finish_reason": why} for i in range(body.get("n") or 1)]
            return self.send(json.dumps({**base, "object": "chat.completion", "choices": choices, "usage": usage}).encode())
        parts = [{"index": 0, "delta": message, "finish_reason": None}, {"index": 0, "delta": {}, "finish_reason": why}]
        events = [f"data: {json.dumps({**base, 'object': 'chat.completion.chunk', 'choices': [p]})}\n\n" for p in parts]
        self.send(("".join(events) + "data: [DONE]\n\n").encode(), "text/event-stream")

    def newer_openai(self, body):
        """OpenAI's newer endpoint, turned into the common form and back."""
        messages = [{"role": "system", "content": body["instructions"]}] if body.get("instructions") else []
        for m in [{"role": "user", "content": body["input"]}] if isinstance(body.get("input"), str) else body.get("input") or []:
            if m.get("type") == "function_call":
                call = {"id": m["call_id"], "type": "function", "function": {"name": m["name"], "arguments": m["arguments"]}}
                if messages and messages[-1].get("tool_calls"):  # one reply that asked for several tools
                    messages[-1]["tool_calls"].append(call)
                else:
                    messages.append({"role": "assistant", "content": None, "tool_calls": [call]})
            elif m.get("type") == "function_call_output":
                messages.append({"role": "tool", "tool_call_id": m["call_id"], "content": m["output"] if isinstance(m["output"], str) else json.dumps(m["output"])})
            elif m.get("type", "message") == "message":
                messages.append({"role": m["role"], "content": words([m])})
        tools = [{"type": "function", "function": {k: t[k] for k in ("name", "description", "parameters") if t.get(k)}} for t in body.get("tools") or [] if t.get("type") == "function"]
        form = (body.get("text") or {}).get("format") or {}
        wanted = {"response_format": {"type": "json_schema", "json_schema": {k: form[k] for k in ("name", "schema", "strict") if k in form}}} if form.get("type") == "json_schema" else {}
        message, _ = respond({"messages": messages, "tools": tools, **wanted}, self.path)
        items = [{"type": "function_call", "id": f"fc_{c['id']}", "call_id": c["id"], "name": c["function"]["name"], "arguments": c["function"]["arguments"], "status": "completed"} for c in message.get("tool_calls") or []]
        if message.get("content"):
            items.insert(0, {"type": "message", "id": "msg_stub", "status": "completed", "role": "assistant", "content": [{"type": "output_text", "text": message["content"], "annotations": []}]})
        usage = {"input_tokens": 1, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 1, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 2}
        whole = {"id": "resp_stub", "object": "response", "created_at": 1, "model": body.get("model", "stub"), "status": "completed", "error": None, "incomplete_details": None, "instructions": None, "metadata": {},
                 "output": items, "parallel_tool_calls": True, "temperature": 1.0, "tool_choice": "auto", "tools": [], "top_p": 1.0, "usage": usage}  # fmt: skip
        if not body.get("stream"):
            return self.send(json.dumps(whole).encode())
        begun = {**whole, "status": "in_progress", "output": [], "usage": None}
        events = [("response.created", {"response": begun}), ("response.in_progress", {"response": begun})]
        for i, item in enumerate(items):
            at = {"output_index": i, "item_id": item["id"]}
            if item["type"] == "message":
                part = item["content"][0]
                events += [("response.output_item.added", {"output_index": i, "item": {**item, "status": "in_progress", "content": []}}), ("response.content_part.added", {**at, "content_index": 0, "part": {**part, "text": ""}}),
                           ("response.output_text.delta", {**at, "content_index": 0, "delta": part["text"], "logprobs": []}), ("response.output_text.done", {**at, "content_index": 0, "text": part["text"], "logprobs": []}),
                           ("response.content_part.done", {**at, "content_index": 0, "part": part})]  # fmt: skip
            else:
                events += [("response.output_item.added", {"output_index": i, "item": {**item, "status": "in_progress", "arguments": ""}}), ("response.function_call_arguments.delta", {**at, "delta": item["arguments"]}),
                           ("response.function_call_arguments.done", {**at, "name": item["name"], "arguments": item["arguments"]})]  # fmt: skip
            events.append(("response.output_item.done", {"output_index": i, "item": item}))
        events.append(("response.completed", {"response": whole}))
        self.send("".join(f"event: {n}\ndata: {json.dumps({'type': n, 'sequence_number': i, **d})}\n\n" for i, (n, d) in enumerate(events)).encode(), "text/event-stream")

    def anthropic(self, body):
        """Anthropic's protocol, turned into the common form and back."""
        messages = [{"role": "system", "content": words([{"content": body["system"]}])}] if body.get("system") else []
        for m in body["messages"]:
            blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
            calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": json.dumps(b["input"])}} for b in blocks if b["type"] == "tool_use"]
            messages += [{"role": "tool", "tool_call_id": b["tool_use_id"], "content": words([{"content": b.get("content") or ""}])} for b in blocks if b["type"] == "tool_result"]
            said = words([{"content": [b for b in blocks if b["type"] == "text"]}])
            if said or calls:
                messages.append({"role": m["role"], "content": said} | ({"tool_calls": calls} if calls else {}))
        tools = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""), "parameters": t["input_schema"]}} for t in body.get("tools") or [] if "input_schema" in t]
        message, _ = respond({"messages": messages, "tools": tools}, self.path)
        calls = message.get("tool_calls") or []
        blocks = ([{"type": "text", "text": message["content"]}] if message.get("content") else []) + [{"type": "tool_use", "id": c["id"], "name": c["function"]["name"], "input": json.loads(c["function"]["arguments"])} for c in calls]
        whole = {"id": "stub", "type": "message", "role": "assistant", "model": body.get("model", "stub"), "stop_reason": "tool_use" if calls else "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
        if not body.get("stream"):
            return self.send(json.dumps({**whole, "content": blocks}).encode())
        events = [("message_start", {"message": {**whole, "content": [], "stop_reason": None}})]
        for i, b in enumerate(blocks):
            text = b["type"] == "text"
            events += [("content_block_start", {"index": i, "content_block": {**b, "text": ""} if text else {**b, "input": {}}}),
                       ("content_block_delta", {"index": i, "delta": {"type": "text_delta", "text": b["text"]} if text else {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}}),
                       ("content_block_stop", {"index": i})]  # fmt: skip
        events += [("message_delta", {"delta": {"stop_reason": whole["stop_reason"], "stop_sequence": None}, "usage": {"output_tokens": 1}}), ("message_stop", {})]
        self.send("".join(f"event: {n}\ndata: {json.dumps({'type': n, **d})}\n\n" for n, d in events).encode(), "text/event-stream")

    def ollama(self, body):
        """Ollama's protocol. Its clients look for a server on port 11434 unless told otherwise."""
        base = {"model": body.get("model", "stub"), "created_at": "2024-01-01T00:00:00Z"}
        if "embed" in self.path:
            CALLS.append({"path": self.path, "key": "", "said": "", "recorded": False})
            given = body.get("input", body.get("prompt", ""))
            rows = [vector(t, 768) for t in (given if isinstance(given, list) else [given])]
            return self.send(json.dumps({**base, "embeddings": rows, "embedding": rows[0]}).encode())
        if self.path.endswith("/show"):
            return self.send(json.dumps({"model_info": {}, "details": {}, "capabilities": ["completion", "tools"]}).encode())
        messages = [{**m, "tool_calls": [{"id": "", "type": "function", "function": {"name": c["function"]["name"], "arguments": json.dumps(c["function"]["arguments"])}} for c in m["tool_calls"]]} if m.get("tool_calls") else m
                    for m in body.get("messages") or [{"role": "user", "content": body.get("prompt", "")}]]  # fmt: skip
        wanted = {"response_format": {"type": "json_schema", "json_schema": {"name": "reply", "schema": body["format"]}}} if isinstance(body.get("format"), dict) else {}
        message, _ = respond({"messages": messages, "tools": body.get("tools") or [], **wanted}, self.path)
        text, calls = message.get("content") or "", [{"function": {"name": c["function"]["name"], "arguments": json.loads(c["function"]["arguments"])}} for c in message.get("tool_calls") or []]
        said = {"response": text} if self.path.endswith("/generate") else {"message": {"role": "assistant", "content": text} | ({"tool_calls": calls} if calls else {})}
        self.send((json.dumps({**base, **said, "done": True, "done_reason": "stop", "prompt_eval_count": 1, "eval_count": 1}) + "\n").encode(), "application/x-ndjson")


def start(replies=None):
    REPLIES.update(replies or {})
    for port in (0, 11434):
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        if not port:
            url = f"http://127.0.0.1:{server.server_port}"
    os.environ.update(OPENAI_API_KEY="stub-not-a-key", OPENAI_BASE_URL=f"{url}/v1", OPENAI_API_BASE=f"{url}/v1", ANTHROPIC_API_KEY="stub-not-a-key", ANTHROPIC_BASE_URL=url)
