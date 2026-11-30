"""Thin wrapper around the Groq chat completion API."""
import logging
import re

import config

logger = logging.getLogger(__name__)

_client = None
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)


def get_client():
    """Return a shared Groq client, or None when no API key is configured."""
    global _client
    if _client is None and config.GROQ_API_KEY:
        from groq import Groq

        _client = Groq(api_key=config.GROQ_API_KEY)
    return _client


def is_configured():
    return bool(config.GROQ_API_KEY)


def _strip_reasoning(text):
    """Remove optional <think>...</think> blocks emitted by reasoning models."""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    if "<think>" in cleaned.lower():
        cleaned = re.split(r"<think>", cleaned, maxsplit=1, flags=re.IGNORECASE)[0]
    return cleaned.strip()


def complete(prompt="", temperature=0.3, max_tokens=512, messages=None):
    """Send a prompt (or explicit messages list) and return the response text.

    Returns None when the API key is missing or the request fails, so callers
    can fall back to a sensible default.
    """
    client = get_client()
    if client is None:
        logger.warning("GROQ_API_KEY is not set; skipping LLM request.")
        return None

    chat_messages = messages if messages is not None else [{"role": "user", "content": prompt}]

    try:
        completion = client.chat.completions.create(
            model=config.GROQ_MODEL,
            messages=chat_messages,
            temperature=temperature,
            max_completion_tokens=max(max_tokens, 256),
            top_p=1,
            stream=False,
        )
        content = completion.choices[0].message.content
        if not content:
            return None
        cleaned = _strip_reasoning(content)
        return cleaned or None
    except Exception as exc:  # noqa: BLE001 - network / API errors must not crash the caller
        logger.error("Groq request failed: %s", exc)
        return None
