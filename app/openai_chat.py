"""An OpenAI key in place of the Anthropic one: the same chat loop, with the request and the answer translated.

chat.think() speaks the Anthropic message format. This adapter takes that format, calls OpenAI's
chat completions, and hands back the answer in the shape think() reads.
"""

import json
from types import SimpleNamespace

import httpx

URL = "https://api.openai.com/v1/chat/completions"


def to_openai(system: str, messages: list[dict]) -> list[dict]:
    out = [{"role": "system", "content": system}]
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            out.append({"role": m["role"], "content": content})
        elif m["role"] == "assistant":
            text = "\n".join(b["text"] for b in content if b["type"] == "text") or None
            calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": json.dumps(b["input"], ensure_ascii=False)}}
                     for b in content if b["type"] == "tool_use"]
            out.append({"role": "assistant", "content": text, **({"tool_calls": calls} if calls else {})})
        else:   # the results of tools, one message each
            out += [{"role": "tool", "tool_call_id": b["tool_use_id"], "content": b["content"]} for b in content if b["type"] == "tool_result"]
    return out


def from_openai(data: dict) -> SimpleNamespace:
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    blocks = []
    if msg.get("content"):
        blocks.append(SimpleNamespace(type="text", text=msg["content"]))
    for c in msg.get("tool_calls") or []:
        try:
            args = json.loads(c["function"].get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        blocks.append(SimpleNamespace(type="tool_use", id=c["id"], name=c["function"]["name"], input=args if isinstance(args, dict) else {}))
    return SimpleNamespace(content=blocks, stop_reason="tool_use" if msg.get("tool_calls") else "end_turn")


class OpenAIChat:
    def __init__(self, api_key: str, model: str, post=None):  # noqa: ANN001
        self.api_key, self.model = api_key, model
        self.post = post or self._post
        self.messages = self   # so client.messages.create(...) works like the Anthropic client

    def _post(self, body: dict) -> dict:
        r = httpx.post(URL, json=body, headers={"Authorization": f"Bearer {self.api_key}"}, timeout=60)
        if r.status_code >= 400:
            raise RuntimeError(f"OpenAI {r.status_code}: {r.text[:300]}")
        return r.json()

    def create(self, *, model: str = "", max_tokens: int = 800, system: str = "", tools: list[dict] | None = None, messages: list[dict]):  # noqa: ARG002
        body = {"model": self.model, "max_completion_tokens": max_tokens, "messages": to_openai(system, messages)}
        if tools:
            body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}} for t in tools]
        return from_openai(self.post(body))
