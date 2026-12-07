"""Provider adapters: one normalized interface, many backends.

Every adapter implements chat (sync + streaming where supported), embeddings,
model discovery and a health check, and reports honest capability flags.
Provider-specific HTTP shapes live here and nowhere else in the codebase.
Errors are normalized to :class:`ProviderError` with secrets redacted.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

import httpx

from grounded.embeddings import FastEmbedEmbedder, HashingEmbedder
from grounded.generation import TemplateGenerator
from grounded.text import split_sentences, tokenize
from rag_studio.security import decrypt_secret, redact


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, unsupported: bool = False):
        super().__init__(message)
        self.status = status
        self.unsupported = unsupported


@dataclass
class ChatResult:
    text: str
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    price_per_1m_usd: float = 0.0


@dataclass
class ProviderConfig:
    type: str
    base_url: str | None = None
    api_key: str = ""
    timeout_s: float = 60.0
    default_params: dict = field(default_factory=dict)


# type -> (default base_url, chat models endpoint style)
TYPE_DEFAULTS: dict[str, str | None] = {
    "mock": None,
    "openai": "https://api.openai.com/v1",
    "openai_compatible": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://localhost:11434/v1",
    "huggingface": "https://router.huggingface.co/v1",
    "custom": None,
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
    "local_fastembed": None,
}

TYPE_LABELS: dict[str, str] = {
    "mock": "Mock (keyless demo/testing)",
    "openai": "OpenAI",
    "openai_compatible": "OpenAI-compatible",
    "groq": "Groq",
    "openrouter": "OpenRouter",
    "ollama": "Ollama (local)",
    "huggingface": "Hugging Face",
    "custom": "Custom OpenAI-compatible endpoint",
    "anthropic": "Anthropic",
    "gemini": "Google Gemini",
    "local_fastembed": "Local fastembed (ONNX)",
}


def _usage(body: dict, price: float = 0.0) -> tuple[int, int, float]:
    usage = body.get("usage") or {}
    # Anthropic/Gemini shapes are mapped by their adapters before this helper.
    prompt = int(usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0)
    completion = int(usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0)
    return prompt, completion, (prompt + completion) / 1_000_000 * price


class BaseAdapter:
    type_id = "base"

    def __init__(self, cfg: ProviderConfig):
        self.cfg = cfg
        self.base_url = (cfg.base_url or TYPE_DEFAULTS.get(cfg.type) or "").rstrip("/")

    def capabilities(self) -> dict:
        return {
            "chat": True,
            "streaming": False,
            "embeddings": True,
            "models": True,
            "rerank": False,
            "vision": False,
        }

    # -- defaults that raise honest "unsupported" errors ---------------------
    def chat(self, messages: Sequence[dict], model: str, **params) -> ChatResult:
        raise ProviderError(f"{self.type_id} does not support chat", unsupported=True)

    def stream_chat(self, messages: Sequence[dict], model: str, **params) -> Iterator[str]:
        # Fallback: one-shot chat yielded as a single chunk. Callers that need
        # true streaming check capabilities() first.
        yield self.chat(messages, model, **params).text

    def embed(self, texts: Sequence[str], model: str, **params) -> list[list[float]]:
        raise ProviderError(f"{self.type_id} does not support embeddings", unsupported=True)

    def list_models(self) -> list[dict]:
        raise ProviderError(f"{self.type_id} does not support model discovery", unsupported=True)

    def health(self) -> dict:
        try:
            models = self.list_models()
            return {"ok": True, "detail": f"{len(models)} models visible"}
        except ProviderError as exc:
            if exc.unsupported:
                # A chat-capable adapter without discovery can still health-check via chat.
                try:
                    self.chat(
                        [{"role": "user", "content": "ping"}],
                        self.cfg.default_params.get("health_model", ""),
                        temperature=0,
                        max_tokens=1,
                    )
                    return {"ok": True, "detail": "chat endpoint reachable (discovery unsupported)"}
                except Exception as chat_exc:
                    return {"ok": False, "detail": str(chat_exc)[:300]}
            return {"ok": False, "detail": str(exc)[:300]}

    def _fail(self, message: str, status: int | None = None) -> ProviderError:
        return ProviderError(redact(message, [self.cfg.api_key]), status=status)

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self.cfg.timeout_s, follow_redirects=True)


class MockAdapter(BaseAdapter):
    """Keyless deterministic provider for demos and tests.

    Chat uses the grounded TemplateGenerator idea over evidence embedded in
    the prompt (``Evidence [chunkid]:`` blocks, as built by the RAG engine);
    embeddings use the grounded hashing embedder — labelled test-only,
    never presented as a semantic model.
    """

    type_id = "mock"

    def __init__(self, cfg: ProviderConfig):
        super().__init__(cfg)
        self._embedder = HashingEmbedder()
        self._generator = TemplateGenerator()

    def capabilities(self) -> dict:
        return {
            "chat": True,
            "streaming": False,
            "embeddings": True,
            "models": True,
            "rerank": False,
            "vision": False,
        }

    def chat(self, messages: Sequence[dict], model: str, **params) -> ChatResult:
        user_text = "\n".join(
            str(m.get("content", "")) for m in messages if m.get("role") == "user"
        )
        evidence = re.findall(
            r"Evidence \[([0-9a-f]{8,32})\][^\n]*:\s*(.*?)(?=\n\nEvidence \[|\n\nQuestion:|$)",
            user_text,
            flags=re.S,
        )
        if evidence:
            bodies = []
            for chunk_id, body in evidence:
                picked = ""
                q_match = re.search(r"Question:\s*(.*)$", user_text, flags=re.S)
                q_words = set(tokenize(q_match.group(1) if q_match else ""))
                sentences = [s for s in split_sentences(body) if len(s) <= 500]
                if sentences:
                    best = max(sentences, key=lambda s: len(set(tokenize(s)) & q_words))
                    # Topicality gate: an extractive sentence must cover a good
                    # share of the question's *content* words to count as
                    # evidence for it — otherwise the mock abstains instead of
                    # citing irrelevance (short questions vs long sentences
                    # make sentence-side overlap the wrong denominator).
                    stopwords = {
                        "what",
                        "is",
                        "the",
                        "a",
                        "an",
                        "of",
                        "do",
                        "does",
                        "how",
                        "in",
                        "on",
                        "for",
                        "to",
                        "and",
                        "by",
                        "are",
                        "was",
                        "were",
                    }
                    q_content = q_words - stopwords
                    words = set(tokenize(best))
                    coverage = (len(words & q_content) / len(q_content)) if q_content else 0.0
                    if coverage >= 0.5:
                        picked = best
                if picked:
                    bodies.append(f"{picked} [{chunk_id}]")
            if bodies:
                return ChatResult(text=" ".join(bodies), model=model or "mock-chat")
            return ChatResult(text="INSUFFICIENT_EVIDENCE", model=model or "mock-chat")
        # Generic chat (rewrites, agent synthesis): echo a deterministic answer.
        last = messages[-1].get("content", "") if messages else ""
        if "INSUFFICIENT" in str(last):
            return ChatResult(text="INSUFFICIENT_EVIDENCE", model=model or "mock-chat")
        return ChatResult(
            text=f"Mock response based on the provided context: {str(last)[:400]}",
            model=model or "mock-chat",
        )

    def embed(self, texts: Sequence[str], model: str, **params) -> list[list[float]]:
        return [row.tolist() for row in self._embedder.embed(list(texts))]

    def list_models(self) -> list[dict]:
        return [
            {"id": "mock-chat", "role": "chat"},
            {"id": "mock-embed", "role": "embedding", "dim": self._embedder.dim},
        ]

    def health(self) -> dict:
        return {"ok": True, "detail": "mock provider (always healthy, no network)"}


class LocalFastEmbedAdapter(BaseAdapter):
    type_id = "local_fastembed"

    def __init__(self, cfg: ProviderConfig):
        super().__init__(cfg)
        self._embedder = FastEmbedEmbedder(
            cfg.default_params.get("model_name", "BAAI/bge-small-en-v1.5")
        )

    def capabilities(self) -> dict:
        c = super().capabilities()
        c.update({"chat": False})
        return c

    def chat(self, messages: Sequence[dict], model: str, **params) -> ChatResult:
        raise ProviderError("local_fastembed provides embeddings only, not chat", unsupported=True)

    def embed(self, texts: Sequence[str], model: str, **params) -> list[list[float]]:
        return [row.tolist() for row in self._embedder.embed(list(texts))]

    def list_models(self) -> list[dict]:
        return [{"id": self._embedder.name, "role": "embedding", "dim": self._embedder.dim}]

    def health(self) -> dict:
        try:
            return {"ok": True, "detail": f"{self._embedder.name} dim={self._embedder.dim}"}
        except Exception as exc:
            return {"ok": False, "detail": str(exc)[:300]}


class OpenAICompatibleAdapter(BaseAdapter):
    """OpenAI / Groq / OpenRouter / Ollama / HF-router / any custom endpoint."""

    type_id = "openai_compatible"

    def capabilities(self) -> dict:
        # Groq (OpenAI-compatible shape, different catalogue) offers chat and
        # models but no embeddings endpoint — advertising embeddings would
        # send users into guaranteed 404s.
        return {
            "chat": True,
            "streaming": True,
            "embeddings": self.cfg.type != "groq",
            "models": True,
            "rerank": False,
            "vision": False,
        }

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.cfg.api_key:
            headers["Authorization"] = f"Bearer {self.cfg.api_key}"
        return headers

    def _payload(self, model: str, params: dict) -> dict:
        payload = {"model": model}
        payload.update({k: v for k, v in params.items() if v is not None})
        payload.update(self.cfg.default_params.get("extra_body", {}))
        return payload

    def chat(self, messages: Sequence[dict], model: str, **params) -> ChatResult:
        payload = self._payload(model, params)
        payload["messages"] = list(messages)
        try:
            with self._client() as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions", json=payload, headers=self._headers()
                )
                resp.raise_for_status()
            body = resp.json()
        except httpx.HTTPStatusError as exc:
            raise self._fail(
                f"chat failed ({exc.response.status_code}): {exc.response.text[:300]}",
                exc.response.status_code,
            ) from exc
        except Exception as exc:
            raise self._fail(f"chat request failed: {exc}") from exc
        text = body["choices"][0]["message"]["content"] or ""
        prompt, completion, cost = _usage(body)
        return ChatResult(
            text=text,
            model=body.get("model", model),
            prompt_tokens=prompt,
            completion_tokens=completion,
            cost_usd=cost,
        )

    def stream_chat(self, messages: Sequence[dict], model: str, **params) -> Iterator[str]:
        payload = self._payload(model, params)
        payload["messages"] = list(messages)
        payload["stream"] = True
        try:
            with (
                self._client() as client,
                client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=self._headers(),
                ) as resp,
            ):
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        delta = json.loads(data)["choices"][0]["delta"].get("content") or ""
                    except Exception:
                        continue
                    if delta:
                        yield delta
        except httpx.HTTPStatusError as exc:
            raise self._fail(
                f"stream failed ({exc.response.status_code}): {exc.response.text[:300]}",
                exc.response.status_code,
            ) from exc
        except ProviderError:
            raise
        except Exception as exc:
            raise self._fail(f"stream request failed: {exc}") from exc

    def embed(self, texts: Sequence[str], model: str, **params) -> list[list[float]]:
        payload = self._payload(model, params)
        payload["input"] = list(texts)
        try:
            with self._client() as client:
                resp = client.post(
                    f"{self.base_url}/embeddings", json=payload, headers=self._headers()
                )
                resp.raise_for_status()
            body = resp.json()
        except httpx.HTTPStatusError as exc:
            raise self._fail(
                f"embeddings failed ({exc.response.status_code}): {exc.response.text[:300]}",
                exc.response.status_code,
            ) from exc
        except Exception as exc:
            raise self._fail(f"embedding request failed: {exc}") from exc
        data = sorted(body.get("data", []), key=lambda d: d.get("index", 0))
        return [[float(x) for x in row["embedding"]] for row in data]

    def list_models(self) -> list[dict]:
        try:
            with self._client() as client:
                resp = client.get(f"{self.base_url}/models", headers=self._headers())
                resp.raise_for_status()
            body = resp.json()
        except httpx.HTTPStatusError as exc:
            raise self._fail(
                f"model discovery failed ({exc.response.status_code})", exc.response.status_code
            ) from exc
        except Exception as exc:
            raise self._fail(f"model discovery failed: {exc}") from exc
        out = []
        for item in body.get("data", []):
            mid = item.get("id", "")
            low = mid.lower()
            if "embed" in low:
                role = "embedding"
            elif any(
                token in low for token in ("whisper", "orpheus", "tts", "prompt-guard", "guard")
            ):
                # ASR/TTS/guard models are not chat models — labelling them
                # "chat" would let users register unusable chat models.
                role = "audio"
            else:
                role = "chat"
            out.append({"id": mid, "role": role})
        return out


class AnthropicAdapter(BaseAdapter):
    type_id = "anthropic"

    def capabilities(self) -> dict:
        return {
            "chat": True,
            "streaming": True,
            "embeddings": False,
            "models": True,
            "rerank": False,
            "vision": True,
        }

    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json",
            "x-api-key": self.cfg.api_key,
            "anthropic-version": "2023-06-01",
        }

    def _split(self, messages):
        system = "\n".join(str(m["content"]) for m in messages if m.get("role") == "system")
        rest = [
            {"role": m.get("role", "user"), "content": str(m.get("content", ""))}
            for m in messages
            if m.get("role") != "system"
        ]
        return system, rest

    def chat(self, messages: Sequence[dict], model: str, **params) -> ChatResult:
        system, rest = self._split(messages)
        payload = {
            "model": model,
            "max_tokens": int(params.get("max_tokens", 1024)),
            "messages": rest,
        }
        if system:
            payload["system"] = system
        for key in ("temperature", "top_p"):
            if params.get(key) is not None:
                payload[key] = params[key]
        try:
            with self._client() as client:
                resp = client.post(
                    f"{self.base_url}/messages", json=payload, headers=self._headers()
                )
                resp.raise_for_status()
            body = resp.json()
        except httpx.HTTPStatusError as exc:
            raise self._fail(
                f"anthropic chat failed ({exc.response.status_code}): {exc.response.text[:300]}",
                exc.response.status_code,
            ) from exc
        except Exception as exc:
            raise self._fail(f"anthropic request failed: {exc}") from exc
        text = "".join(
            b.get("text", "") for b in body.get("content", []) if b.get("type") == "text"
        )
        prompt, completion, cost = _usage(body)
        return ChatResult(
            text=text,
            model=body.get("model", model),
            prompt_tokens=prompt,
            completion_tokens=completion,
            cost_usd=cost,
        )

    def stream_chat(self, messages: Sequence[dict], model: str, **params) -> Iterator[str]:
        system, rest = self._split(messages)
        payload = {
            "model": model,
            "max_tokens": int(params.get("max_tokens", 1024)),
            "messages": rest,
            "stream": True,
        }
        if system:
            payload["system"] = system
        try:
            with (
                self._client() as client,
                client.stream(
                    "POST", f"{self.base_url}/messages", json=payload, headers=self._headers()
                ) as resp,
            ):
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        event = json.loads(line[5:])
                    except Exception:
                        continue
                    delta = event.get("delta") or {}
                    if event.get("type") == "content_block_delta" and delta.get("text"):
                        yield delta["text"]
        except Exception as exc:
            if isinstance(exc, ProviderError):
                raise
            raise self._fail(f"anthropic stream failed: {exc}") from exc

    def embed(self, texts: Sequence[str], model: str, **params) -> list[list[float]]:
        raise ProviderError(
            "Anthropic does not offer an embeddings API; configure another embedding provider",
            unsupported=True,
        )

    def list_models(self) -> list[dict]:
        try:
            with self._client() as client:
                resp = client.get(f"{self.base_url}/models", headers=self._headers())
                resp.raise_for_status()
            body = resp.json()
        except Exception as exc:
            raise self._fail(f"anthropic model discovery failed: {exc}") from exc
        return [{"id": m.get("id", ""), "role": "chat"} for m in body.get("data", [])]


class GeminiAdapter(BaseAdapter):
    type_id = "gemini"

    def capabilities(self) -> dict:
        return {
            "chat": True,
            "streaming": False,
            "embeddings": True,
            "models": True,
            "rerank": False,
            "vision": True,
        }

    def _url(self, model: str, verb: str) -> str:
        return f"{self.base_url}/models/{model}:{verb}"

    def _headers(self) -> dict:
        return {"Content-Type": "application/json", "x-goog-api-key": self.cfg.api_key}

    def chat(self, messages: Sequence[dict], model: str, **params) -> ChatResult:
        system = "\n".join(str(m["content"]) for m in messages if m.get("role") == "system")
        contents = [
            {
                "role": "model" if m.get("role") == "assistant" else "user",
                "parts": [{"text": str(m.get("content", ""))}],
            }
            for m in messages
            if m.get("role") != "system"
        ]
        payload: dict = {"contents": contents}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        generation: dict = {}
        if params.get("temperature") is not None:
            generation["temperature"] = params["temperature"]
        if params.get("max_tokens") is not None:
            generation["maxOutputTokens"] = params["max_tokens"]
        if generation:
            payload["generationConfig"] = generation
        try:
            with self._client() as client:
                resp = client.post(
                    self._url(model, "generateContent"), json=payload, headers=self._headers()
                )
                resp.raise_for_status()
            body = resp.json()
        except httpx.HTTPStatusError as exc:
            raise self._fail(
                f"gemini chat failed ({exc.response.status_code}): {exc.response.text[:300]}",
                exc.response.status_code,
            ) from exc
        except Exception as exc:
            raise self._fail(f"gemini request failed: {exc}") from exc
        text = ""
        for cand in body.get("candidates", []):
            for part in cand.get("content", {}).get("parts", []):
                text += part.get("text", "")
        usage = body.get("usageMetadata") or {}
        return ChatResult(
            text=text,
            model=model,
            prompt_tokens=int(usage.get("promptTokenCount", 0)),
            completion_tokens=int(usage.get("candidatesTokenCount", 0)),
        )

    def embed(self, texts: Sequence[str], model: str, **params) -> list[list[float]]:
        out = []
        try:
            with self._client() as client:
                for text in texts:
                    resp = client.post(
                        self._url(model, "embedContent"),
                        json={"content": {"parts": [{"text": text}]}},
                        headers=self._headers(),
                    )
                    resp.raise_for_status()
                    out.append([float(x) for x in resp.json()["embedding"]["values"]])
        except Exception as exc:
            raise self._fail(f"gemini embedding failed: {exc}") from exc
        return out

    def list_models(self) -> list[dict]:
        try:
            with self._client() as client:
                resp = client.get(f"{self.base_url}/models", headers=self._headers())
                resp.raise_for_status()
            body = resp.json()
        except Exception as exc:
            raise self._fail(f"gemini model discovery failed: {exc}") from exc
        out = []
        for item in body.get("models", []):
            name = item.get("name", "").replace("models/", "")
            methods = item.get("supportedGenerationMethods", [])
            if "embedContent" in methods:
                out.append({"id": name, "role": "embedding"})
            if "generateContent" in methods:
                out.append({"id": name, "role": "chat"})
        return out


_ADAPTERS: dict[str, type[BaseAdapter]] = {
    "mock": MockAdapter,
    "openai": OpenAICompatibleAdapter,
    "openai_compatible": OpenAICompatibleAdapter,
    "groq": OpenAICompatibleAdapter,
    "openrouter": OpenAICompatibleAdapter,
    "ollama": OpenAICompatibleAdapter,
    "huggingface": OpenAICompatibleAdapter,
    "custom": OpenAICompatibleAdapter,
    "anthropic": AnthropicAdapter,
    "gemini": GeminiAdapter,
    "local_fastembed": LocalFastEmbedAdapter,
}


def adapter_for(
    provider_type: str,
    *,
    base_url: str | None,
    api_key: str,
    timeout_s: float = 60.0,
    default_params: dict | None = None,
) -> BaseAdapter:
    cls = _ADAPTERS.get(provider_type)
    if cls is None:
        raise ProviderError(f"unknown provider type: {provider_type}", unsupported=True)
    return cls(
        ProviderConfig(
            type=provider_type,
            base_url=base_url,
            api_key=api_key,
            timeout_s=timeout_s,
            default_params=default_params or {},
        )
    )


def adapter_for_record(provider, *, encryption_key: bytes) -> BaseAdapter:
    api_key = (
        decrypt_secret(provider.encrypted_api_key or "", key=encryption_key)
        if provider.encrypted_api_key
        else ""
    )
    return adapter_for(
        provider.type,
        base_url=provider.base_url,
        api_key=api_key,
        timeout_s=provider.timeout_s or 60.0,
        default_params=provider.config or {},
    )


def known_types() -> list[dict]:
    out = []
    for type_id, label in TYPE_LABELS.items():
        probe = _ADAPTERS[type_id](ProviderConfig(type=type_id))
        try:
            caps = probe.capabilities()
        except Exception:
            caps = {}
        out.append(
            {
                "type": type_id,
                "label": label,
                "default_base_url": TYPE_DEFAULTS.get(type_id),
                "capabilities": caps,
            }
        )
    return out
