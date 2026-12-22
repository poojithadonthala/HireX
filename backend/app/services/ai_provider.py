"""Small, sanitized HTTP boundary for optional AI providers."""

from __future__ import annotations

import json
import os
import socket
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from fastapi import HTTPException


def _is_timeout(error: BaseException) -> bool:
    if isinstance(error, (TimeoutError, socket.timeout)):
        return True
    return isinstance(error, URLError) and isinstance(error.reason, (TimeoutError, socket.timeout))


def llm_config(*, feature: str) -> dict:
    """Resolve an LLM provider config.

    Supports Gemini and OpenAI-compatible chat providers (Groq/OpenAI/etc).
    Env names: HIREX_LLM_PROVIDER, HIREX_LLM_API_KEY, HIREX_LLM_MODEL, HIREX_LLM_BASE_URL.
    OPENAI_API_KEY is accepted as a fallback key for OpenAI-compatible providers.
    """
    provider = (os.getenv("HIREX_LLM_PROVIDER") or "").strip().lower()
    base = (os.getenv("HIREX_LLM_BASE_URL") or "").strip().rstrip("/")
    api_key = (os.getenv("HIREX_LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()
    model = (os.getenv("HIREX_LLM_MODEL") or "").strip()
    if not provider:
        if "generativelanguage.googleapis.com" in base:
            provider = "gemini"
        elif "groq.com" in base:
            provider = "groq"
        else:
            provider = "openai-compatible"
    if provider not in {"gemini", "groq", "openai-compatible", "openai"}:
        raise HTTPException(503, f"The AI provider is not set up correctly on this server, so {feature} cannot run. Contact the administrator.")
    if not api_key:
        raise HTTPException(503, f"The AI provider is not set up on this server yet, so {feature} cannot run. Contact the administrator.")
    if provider == "gemini":
        base = base or "https://generativelanguage.googleapis.com/v1beta"
        model = model or "gemini-1.5-flash"
        url = f"{base}/models/{model}:generateContent"
        return {"provider": "gemini", "api_key": api_key, "model": model, "base_url": base, "url": url}
    if not base:
        base = "https://api.groq.com/openai/v1" if provider == "groq" else "https://api.openai.com/v1"
    model = model or ("llama-3.1-8b-instant" if provider == "groq" else "gpt-4o-mini")
    return {"provider": "openai-compatible", "api_key": api_key, "model": model, "base_url": base, "url": f"{base}/chat/completions"}


def build_chat_request(*, feature: str, system: str, user: str, max_tokens: int, temperature: float = 0.35, timeout: int = 20, json_object: bool = True):
    cfg = llm_config(feature=feature)
    if cfg["provider"] == "gemini":
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens, **({"responseMimeType": "application/json"} if json_object else {})},
        }
        req = Request(cfg["url"], data=json.dumps(payload).encode("utf-8"), headers={"x-goog-api-key": cfg["api_key"], "Content-Type": "application/json"})
        return req, float(timeout), cfg["provider"]
    payload = {
        "model": cfg["model"],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    if json_object:
        payload["response_format"] = {"type": "json_object"}
    req = Request(cfg["url"], data=json.dumps(payload).encode("utf-8"), headers={"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"})
    return req, float(timeout), cfg["provider"]


def build_assessment_request(*, system: str, user: str, max_tokens: int, temperature: float, timeout: int):
    """Use OpenAI Responses for OpenAI itself and chat completions elsewhere."""
    cfg = llm_config(feature="AI question generation")
    if cfg["provider"] == "openai-compatible" and urlparse(cfg["base_url"]).hostname == "api.openai.com":
        payload = {
            "model": cfg["model"],
            "instructions": system,
            "input": user,
            "max_output_tokens": max_tokens,
            "temperature": temperature,
            "text": {"format": {"type": "json_object"}},
        }
        request = Request(
            f"{cfg['base_url']}/responses",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"},
        )
        return request, float(timeout), cfg["provider"]
    return build_chat_request(
        feature="AI question generation", system=system, user=user, max_tokens=max_tokens,
        temperature=temperature, timeout=timeout, json_object=True,
    )


def extract_chat_text(response: dict, *, provider: str) -> str:
    if provider == "gemini":
        candidates = response.get("candidates")
        if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
            raise ValueError("Missing Gemini candidate")
        content = candidates[0].get("content")
        if not isinstance(content, dict):
            raise ValueError("Missing Gemini content")
        parts = content.get("parts")
        if not isinstance(parts, list):
            raise ValueError("Missing Gemini parts")
        texts = [part.get("text") for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str)]
        text = "".join(texts).strip()
        if not text:
            raise ValueError("Missing Gemini text")
        return text
    # OpenAI's Responses API uses output_text, while chat-completions providers
    # return choices[].message.content. Accept either structured response shape.
    output_text = response.get("output_text")
    if isinstance(output_text, str):
        return output_text
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("Missing completion choice")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise ValueError("Missing completion message")
    content = message.get("content")
    if isinstance(content, list):
        parts = [part.get("text") for part in content if isinstance(part, dict) and isinstance(part.get("text"), str)]
        content = "".join(parts)
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Missing completion content")
    return content


def post_json(request: Request, *, timeout: float, feature: str,
              opener: Callable | None = None, sleeper: Callable | None = None,
              max_response_bytes: int = 2_000_000) -> dict:
    """POST once plus at most one short retry for transient provider failures.

    Provider response bodies and transport exception strings are intentionally
    never reflected to API callers; they can contain prompts or credentials.
    """
    opener = opener or urlopen
    sleeper = sleeper or time.sleep
    attempts = 2
    for attempt in range(attempts):
        try:
            with opener(request, timeout=timeout) as response:
                raw = response.read(max_response_bytes + 1)
            if len(raw) > max_response_bytes:
                raise ValueError("Provider response exceeded the configured size limit")
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Provider response must be a JSON object")
            return payload
        except HTTPError as error:
            status = int(error.code or 0)
            error.close()
            if status == 429:
                if attempt + 1 < attempts:
                    sleeper(0.15)
                    continue
                raise HTTPException(503, f"The {feature} provider is rate-limiting requests or its quota is unavailable. Retry later.") from None
            if status in {408, 500, 502, 503, 504} and attempt + 1 < attempts:
                sleeper(0.15)
                continue
            if status in {401, 403, 404}:
                raise HTTPException(503, f"The {feature} provider configuration or credentials were rejected. Contact the administrator.") from None
            if status in {408, 500, 502, 503, 504}:
                raise HTTPException(503, f"The {feature} provider is temporarily unavailable. Retry later.") from None
            raise HTTPException(502, f"The {feature} provider rejected the request (HTTP {status}). Check its model and request configuration.") from None
        except (URLError, TimeoutError, socket.timeout, OSError) as error:
            if attempt + 1 < attempts:
                sleeper(0.15)
                continue
            if _is_timeout(error):
                raise HTTPException(504, f"The {feature} provider timed out. Saved work is preserved; retry later.") from None
            raise HTTPException(503, f"The {feature} provider is unavailable. Saved work is preserved; retry later.") from None
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            raise HTTPException(502, f"The {feature} provider returned an unreadable response. No generated result was saved.") from None
    raise HTTPException(503, f"The {feature} provider is unavailable. Saved work is preserved; retry later.")
