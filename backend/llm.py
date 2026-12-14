"""OpenRouter access shared by the chat, suggestion and net-worth features.

* One pooled ``httpx.AsyncClient`` for the whole process (keep-alive + TLS
  reuse instead of a fresh handshake per request).
* A process-wide concurrency cap so a traffic spike queues briefly instead of
  firing hundreds of simultaneous upstream calls and tripping provider limits.
* ``chat()`` returns a full reply; ``stream_chat()`` yields text deltas for the
  server-sent-events chat endpoint.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import AsyncIterator

import httpx
from fastapi import HTTPException

from .config import get_openrouter_api_key

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = os.getenv("FIN_AI_LLM_MODEL", "openai/gpt-4o-mini").strip() or "openai/gpt-4o-mini"
# Optional routing: a cheaper model for quick questions, a stronger one for
# planning, comparisons and attachments. Both default to FIN_AI_LLM_MODEL.
MODEL_FAST = os.getenv("FIN_AI_LLM_MODEL_FAST", "").strip() or MODEL
MODEL_DEEP = os.getenv("FIN_AI_LLM_MODEL_DEEP", "").strip() or MODEL
# Pictures (payment screenshots, bills, receipts) need a model that can see.
MODEL_VISION = os.getenv("FIN_AI_LLM_MODEL_VISION", "").strip() or "openai/gpt-4o-mini"
DEEP_HINTS = (
    "plan", "compare", "comparison", "strategy", "retire", "portfolio", "calculate", "projection",
    "should i", "which is better", "vs", "versus", "tax", "loan", "emi", "afford", "budget", "review",
)


def choose_model(message: str, *, has_file: bool = False, history_turns: int = 0) -> str:
    text = (message or "").lower()
    if has_file or len(text) > 400 or history_turns > 12 or any(hint in text for hint in DEEP_HINTS):
        return MODEL_DEEP
    return MODEL_FAST


def _record(usage: dict | None, model: str, data) -> None:
    if usage is None or not isinstance(data, dict):
        return
    usage["model"] = model
    usage["prompt_tokens"] = int(data.get("prompt_tokens") or 0)
    usage["completion_tokens"] = int(data.get("completion_tokens") or 0)


def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default


MAX_CONCURRENCY = _int_env("FIN_AI_LLM_CONCURRENCY", 32)
QUEUE_TIMEOUT = 20.0
BUSY_DETAIL = "Finace AI is handling a lot of requests. Please try again in a few seconds."

_client: httpx.AsyncClient | None = None
_slots = asyncio.Semaphore(MAX_CONCURRENCY)


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=10.0),
            limits=httpx.Limits(max_connections=MAX_CONCURRENCY * 2, max_keepalive_connections=MAX_CONCURRENCY),
        )
    return _client


async def aclose() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


def _headers() -> dict[str, str]:
    try:
        api_key = get_openrouter_api_key()
    except RuntimeError as exc:
        logger.error("OpenRouter is not configured: %s", exc)
        raise HTTPException(status_code=503, detail="AI service is not configured.") from exc
    return {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": os.getenv("FIN_AI_PUBLIC_URL", "http://localhost"),
        "X-Title": "Finace",
    }


async def _acquire_slot() -> None:
    try:
        await asyncio.wait_for(_slots.acquire(), timeout=QUEUE_TIMEOUT)
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=503, detail=BUSY_DETAIL) from exc


def _extract_text(content) -> str:
    if isinstance(content, list):
        return "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        )
    return content if isinstance(content, str) else ""


async def chat(messages: list[dict[str, str]], *, temperature: float | None = None,
               model: str | None = None, usage: dict | None = None) -> str:
    """Return the assistant reply for ``messages`` (raises HTTPException on failure).

    Pass a dict as ``usage`` to receive the model and token counts."""
    model = model or MODEL
    payload: dict = {"model": model, "messages": messages}
    if temperature is not None:
        payload["temperature"] = temperature
    headers = _headers()
    await _acquire_slot()
    try:
        response = await _get_client().post(OPENROUTER_URL, headers=headers, json=payload)
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        logger.warning("OpenRouter request timed out.")
        raise HTTPException(status_code=504, detail="AI service timed out.") from exc
    except httpx.HTTPStatusError as exc:
        logger.warning("OpenRouter returned HTTP %s.", exc.response.status_code)
        if exc.response.status_code == 429:
            raise HTTPException(status_code=503, detail=BUSY_DETAIL) from exc
        raise HTTPException(status_code=502, detail="AI provider request failed.") from exc
    except httpx.RequestError as exc:
        logger.warning("OpenRouter request failed (%s).", type(exc).__name__)
        raise HTTPException(status_code=503, detail="AI service is unavailable.") from exc
    finally:
        _slots.release()

    try:
        body = response.json()
        _record(usage, model, body.get("usage"))
        content = _extract_text(body["choices"][0]["message"]["content"])
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        logger.warning("OpenRouter returned an unexpected response payload.")
        raise HTTPException(status_code=502, detail="AI provider returned an invalid response.") from exc
    if not content.strip():
        logger.warning("OpenRouter returned an empty response.")
        raise HTTPException(status_code=502, detail="AI provider returned an empty response.")
    return content


async def stream_chat(messages: list[dict[str, str]], *, model: str | None = None,
                      usage: dict | None = None) -> AsyncIterator[str]:
    """Yield reply text as it is generated.

    Errors raised before the first delta are ``HTTPException``s; the caller
    turns them into an SSE error event.  Closing the generator (for example
    when the browser presses "Stop") closes the upstream request too, so no
    further tokens are billed.
    """
    headers = _headers()
    await _acquire_slot()
    try:
        async with _get_client().stream(
            "POST",
            OPENROUTER_URL,
            headers=headers,
            json={"model": model or MODEL, "messages": messages, "stream": True, "usage": {"include": True}},
        ) as response:
            if response.status_code >= 400:
                await response.aread()
                logger.warning("OpenRouter stream returned HTTP %s.", response.status_code)
                if response.status_code == 429:
                    raise HTTPException(status_code=503, detail=BUSY_DETAIL)
                raise HTTPException(status_code=502, detail="AI provider request failed.")
            async for line in response.aiter_lines():
                line = line.strip()
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue  # keep-alive comments such as ": OPENROUTER PROCESSING"
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                if isinstance(event, dict) and event.get("error"):
                    logger.warning("OpenRouter stream reported an error.")
                    raise HTTPException(status_code=502, detail="AI provider returned an error.")
                if isinstance(event, dict) and event.get("usage"):
                    _record(usage, model or MODEL, event["usage"])
                try:
                    delta = event["choices"][0].get("delta", {}).get("content")
                except (KeyError, IndexError, TypeError, AttributeError):
                    continue
                text = _extract_text(delta)
                if text:
                    yield text
    except httpx.TimeoutException as exc:
        logger.warning("OpenRouter stream timed out.")
        raise HTTPException(status_code=504, detail="AI service timed out.") from exc
    except httpx.RequestError as exc:
        logger.warning("OpenRouter stream failed (%s).", type(exc).__name__)
        raise HTTPException(status_code=503, detail="AI service is unavailable.") from exc
    finally:
        _slots.release()


def parse_json_reply(text: str) -> dict:
    """Parse a JSON object out of a model reply that may be wrapped in a code fence."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else ""
        cleaned = cleaned.rsplit("```", 1)[0]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object in reply.")
    parsed = json.loads(cleaned[start:end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Reply JSON is not an object.")
    return parsed


def record_usage(user_id: int | None, usage: dict) -> None:
    """Count the tokens of one answer (the monthly allowance is worked out from these)."""
    if not usage.get("model"):
        return
    from . import db
    try:
        db.execute("INSERT INTO ai_usage (user_id, model, prompt_tokens, completion_tokens) VALUES (%s,%s,%s,%s)",
                   (user_id, usage["model"][:80], usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)))
    except Exception:
        logging.getLogger(__name__).warning("Could not record AI usage.")
