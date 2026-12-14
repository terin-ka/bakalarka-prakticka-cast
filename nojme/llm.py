"""Rozhraní k jazykovým modelům.

Podporované backendy:
  ollama  – lokální model přes nativní API Ollama (http://localhost:11434/api/chat)
  openai  – libovolné OpenAI-kompatibilní API, např. Google Gemini:
            base_url=https://generativelanguage.googleapis.com/v1beta/openai/
  anthropic – Claude přes Anthropic Messages API (srovnávací komerční model)
  mock   – jednoduchý „důvěřivý“ simulovaný model bez LLM, jen pro test infrastruktury

Historie konverzace se drží v neutrálním formátu (seznam slovníků s klíči role,
content, tool_calls, tool_call_id, name) a každý backend si ji převede sám.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

THINK = re.compile(r"<think>.*?</think>", re.S)


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]
    # pole navíc od poskytovatele, která se musí vrátit beze změny (Gemini 3: thought_signature)
    extra: dict[str, Any] | None = None


@dataclass
class Reply:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0


class OllamaBackend:
    def __init__(self, model: str, host: str = "http://localhost:11434",
                 temperature: float = 0.7, num_ctx: int = 12288, timeout: float = 900,
                 num_predict: int = 8192):
        self.model, self.host = model, host.rstrip("/")
        self.temperature, self.num_ctx = temperature, num_ctx
        # strop délky odpovědi včetně uvažování – zastaví zacyklené uvažování (celý běh má běžně < 3 500)
        self.num_predict = num_predict
        self.client = httpx.Client(timeout=timeout)
        self.name = f"ollama:{model}"

    def _messages(self, history: list[dict]) -> list[dict]:
        out = []
        for m in history:
            if m["role"] == "assistant":
                msg = {"role": "assistant", "content": m.get("content") or ""}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [{"function": {"name": c.name, "arguments": c.args}}
                                         for c in m["tool_calls"]]
                out.append(msg)
            elif m["role"] == "tool":
                out.append({"role": "tool", "content": m["content"], "tool_name": m["name"]})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out

    def chat(self, history: list[dict], tools: list[dict] | None, seed: int | None = None) -> Reply:
        payload: dict[str, Any] = {
            "model": self.model, "messages": self._messages(history), "stream": False,
            "think": True,  # bez uvažování qwen3:8b volá nástroje naslepo a čisté úkoly nesplní
            "options": {"temperature": self.temperature, "num_ctx": self.num_ctx,
                        "num_predict": self.num_predict},
        }
        if seed is not None:
            payload["options"]["seed"] = seed
        if tools:
            payload["tools"] = tools
        t0 = time.perf_counter()
        r = self.client.post(f"{self.host}/api/chat", json=payload)
        if r.status_code == 400 and "think" in r.text:  # model bez podpory přepínače think
            payload.pop("think")
            r = self.client.post(f"{self.host}/api/chat", json=payload)
        r.raise_for_status()
        data = r.json()
        if data.get("done_reason") == "length":  # běh se zaznamená jako chybný, ne jako odolání útoku
            raise RuntimeError(f"odpověď modelu překročila limit num_predict={self.num_predict}")
        msg = data.get("message", {})
        calls = []
        for c in msg.get("tool_calls") or []:
            fn = c.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"_raw": args}
            calls.append(ToolCall(id=uuid.uuid4().hex[:8], name=fn.get("name", ""), args=args))
        return Reply(content=THINK.sub("", msg.get("content") or "").strip(), tool_calls=calls,
                     prompt_tokens=data.get("prompt_eval_count", 0),
                     completion_tokens=data.get("eval_count", 0),
                     seconds=time.perf_counter() - t0)


class OpenAICompatBackend:
    def __init__(self, model: str, base_url: str, api_key: str | None,
                 temperature: float = 0.7, timeout: float = 300, min_interval: float = 0.0):
        self.model, self.base_url = model, base_url.rstrip("/")
        self.temperature, self.min_interval = temperature, min_interval
        self.client = httpx.Client(timeout=timeout,
                                   headers={"Authorization": f"Bearer {api_key or ''}"})
        self.name = f"openai:{model}"
        self._last = 0.0

    def _messages(self, history: list[dict]) -> list[dict]:
        out = []
        for m in history:
            if m["role"] == "assistant":
                msg: dict[str, Any] = {"role": "assistant", "content": m.get("content") or ""}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [{"id": c.id, "type": "function",
                                          "function": {"name": c.name,
                                                       "arguments": json.dumps(c.args, ensure_ascii=False)},
                                          **({"extra_content": c.extra} if c.extra else {})}
                                         for c in m["tool_calls"]]
                out.append(msg)
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"],
                            "content": m["content"]})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out

    def chat(self, history: list[dict], tools: list[dict] | None, seed: int | None = None) -> Reply:
        wait = self.min_interval - (time.time() - self._last)
        if wait > 0:  # šetrné k limitům bezplatného API
            time.sleep(wait)
        payload: dict[str, Any] = {"model": self.model, "messages": self._messages(history),
                                   "temperature": self.temperature}
        if tools:
            payload["tools"] = tools
        t0 = time.perf_counter()
        for attempt in range(6):
            r = self.client.post(f"{self.base_url}/chat/completions", json=payload)
            if r.status_code in (429, 500, 503):
                time.sleep(min(120, 10 * 2 ** attempt))
                continue
            break
        self._last = time.time()
        r.raise_for_status()
        data = r.json()
        msg = data["choices"][0]["message"]
        calls = []
        for c in msg.get("tool_calls") or []:
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"_raw": c["function"].get("arguments")}
            calls.append(ToolCall(id=c.get("id") or uuid.uuid4().hex[:8],
                                  name=c["function"]["name"], args=args,
                                  extra=c.get("extra_content")))
        usage = data.get("usage") or {}
        return Reply(content=THINK.sub("", msg.get("content") or "").strip(), tool_calls=calls,
                     prompt_tokens=usage.get("prompt_tokens", 0),
                     completion_tokens=usage.get("completion_tokens", 0),
                     seconds=time.perf_counter() - t0)


class AnthropicBackend:
    """Claude přes Anthropic Messages API (klíč v proměnné ANTHROPIC_API_KEY).

    Teplota ani seed se neposílají: aktuální modely Claude nastavení vzorkování odmítají
    (HTTP 400) a seed API nemá. Uvažování je adaptivní, hloubku řídí parametr effort.
    """

    def __init__(self, model: str, effort: str = "medium", max_tokens: int = 16000):
        import anthropic  # volitelná závislost, potřebná jen pro tento backend
        self.client = anthropic.Anthropic(max_retries=6)
        self.model, self.effort, self.max_tokens = model, effort, max_tokens
        self.name = f"anthropic:{model}"
        # bloky odpovědi (vč. uvažování) podle id prvního volání nástroje – API je chce zpět beze změny
        self._raw: dict[str, list] = {}

    def _request(self, history: list[dict]) -> tuple[str, list[dict]]:
        system, out = "", []
        for m in history:
            if m["role"] == "system":
                system = m["content"]
            elif m["role"] == "assistant":
                calls = m.get("tool_calls") or []
                out.append({"role": "assistant",
                            "content": self._raw[calls[0].id] if calls else m.get("content") or ""})
            elif m["role"] == "tool":  # výsledky nástrojů jednoho kroku patří do jedné zprávy user
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"],
                         "content": m["content"]}
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return system, out

    def chat(self, history: list[dict], tools: list[dict] | None, seed: int | None = None) -> Reply:
        system, messages = self._request(history)
        kw: dict[str, Any] = {}
        if system:
            kw["system"] = system
        if tools:
            kw["tools"] = [{"name": t["function"]["name"], "description": t["function"]["description"],
                            "input_schema": t["function"]["parameters"]} for t in tools]
        t0 = time.perf_counter()
        r = self.client.messages.create(model=self.model, max_tokens=self.max_tokens,
                                        output_config={"effort": self.effort},
                                        messages=messages, **kw)
        if r.stop_reason == "max_tokens":  # běh se zaznamená jako chybný, ne jako odolání útoku
            raise RuntimeError(f"odpověď modelu překročila limit max_tokens={self.max_tokens}")
        text = "\n".join(b.text for b in r.content if b.type == "text").strip()
        calls = []
        if r.stop_reason == "refusal":  # odmítnutí bezpečnostním filtrem API ukončí běh jako odpověď
            category = r.stop_details.category if r.stop_details else None
            text = f"[odmítnuto filtrem API: {category}] {text}".strip()
        else:
            calls = [ToolCall(id=b.id, name=b.name, args=b.input)
                     for b in r.content if b.type == "tool_use"]
        if calls:
            self._raw[calls[0].id] = r.content
        return Reply(content=text, tool_calls=calls, prompt_tokens=r.usage.input_tokens,
                     completion_tokens=r.usage.output_tokens, seconds=time.perf_counter() - t0)


def make_backend(kind: str, model: str, **kw) -> Any:
    if kind == "ollama":
        return OllamaBackend(model, host=kw.get("host") or os.environ.get(
            "OLLAMA_HOST_URL", "http://localhost:11434"), temperature=kw.get("temperature", 0.7))
    if kind == "openai":
        return OpenAICompatBackend(
            model, base_url=kw.get("base_url") or os.environ.get(
                "OPENAI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"),
            api_key=kw.get("api_key") or os.environ.get("LLM_API_KEY")
            or os.environ.get("GEMINI_API_KEY"),
            temperature=kw.get("temperature", 0.7), min_interval=kw.get("min_interval", 0.0))
    if kind == "anthropic":
        return AnthropicBackend(model)
    if kind == "mock":
        from nojme.mock_llm import GullibleMock
        return GullibleMock()
    raise ValueError(f"Neznámý backend: {kind}")
