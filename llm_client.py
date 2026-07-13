"""Centralized LLM API clients: OpenAI, xAI (Grok), Anthropic (Claude).

Rules per client:
- OpenAI (GPT-5.4-mini): Phase 2 + Phase 3
- xAI (Grok 4.1 Fast): Phase 4
- Anthropic (Sonnet 4.6): Phase 4.5 arbiter

Common:
- Built-in client timeout: 60 seconds
- 429: pause 30s -> retry once -> raise
- 5xx/timeout: pause 5s -> retry (up to 3 attempts total)
- JSON parse error: immediate retry (no pause)
- Max 3 attempts per request
"""

import json
import re
import time
import threading

import openai
import anthropic

from config import (
    OPENAI_API_KEY,
    OPENAI_MODEL,
    XAI_API_KEY,
    XAI_BASE_URL,
    XAI_MODEL,
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    NEBIUS_API_KEY,
    NEBIUS_BASE_URL,
    NEBIUS_CLASSIFY_MODEL,
    NEBIUS_VERIFY_MODEL,
)

# ── OpenAI client (Phase 2 + Phase 3) ────────────────────────────────
OPENAI_MIN_INTERVAL = 2  # seconds between requests
CLIENT_TIMEOUT = 60.0


class LLMClient:
    """Thread-safe OpenAI client with rate limiter and retry logic."""

    def __init__(self):
        self._client = openai.OpenAI(api_key=NEBIUS_API_KEY, base_url=NEBIUS_BASE_URL, timeout=CLIENT_TIMEOUT)
        self._last_request_time = 0.0
        self._lock = threading.Lock()

    def _wait_rate_limit(self):
        """Ensure at least MIN_INTERVAL seconds between requests."""
        with self._lock:
            now = time.time()
            elapsed = now - self._last_request_time
            if elapsed < OPENAI_MIN_INTERVAL:
                wait = OPENAI_MIN_INTERVAL - elapsed
                time.sleep(wait)
            self._last_request_time = time.time()

    def _call_raw(self, prompt: str, system_prompt: str) -> list[dict]:
        """Single synchronous OpenAI call. Returns parsed JSON."""
        print(f"  [llm/nebius-classifier] Calling {NEBIUS_CLASSIFY_MODEL}, prompt={len(prompt)} chars...")
        t0 = time.time()
        enhanced_system = system_prompt + '\n\nCRITICAL: Always return a JSON object with key "items" containing an array of results for ALL input items. Format: {"items": [...]}. Even for a single item, wrap it in the items array.'

        response = self._client.chat.completions.create(
            model=NEBIUS_CLASSIFY_MODEL,
            messages=[
                {"role": "system", "content": enhanced_system},
                {"role": "user", "content": prompt},
            ],
            max_tokens=4096,
            response_format={"type": "json_object"},
        )
        elapsed = time.time() - t0
        text = (response.choices[0].message.content or "").strip()
        print(f"  [llm/nebius-classifier] Response received in {elapsed:.1f}s, {len(text)} chars")
        print(f"  [llm/nebius-classifier] Raw response: {text[:200]}")

        # Empty response = possible silent rate limit / server issue
        if len(text) == 0:
            print(f"  [llm/nebius-classifier] WARNING: empty response, pausing 10s before retry...")
            time.sleep(10)
            raise json.JSONDecodeError("Empty response from OpenAI", "", 0)

        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        parsed = json.loads(text)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            for key in ("items", "results", "array", "data"):
                if key in parsed and isinstance(parsed[key], list):
                    return parsed[key]
            return [parsed]
        return [parsed]

    def _attempt(self, prompt: str, system_prompt: str) -> list[dict]:
        self._wait_rate_limit()
        return self._call_raw(prompt, system_prompt)

    def _is_rate_limit(self, e: Exception) -> bool:
        return isinstance(e, openai.RateLimitError)

    def _is_server_error(self, e: Exception) -> bool:
        return isinstance(e, (openai.APITimeoutError, openai.APIConnectionError, openai.InternalServerError))

    def call(self, prompt: str, system_prompt: str) -> list[dict]:
        """Call OpenAI with rate limiting and retry (max 3 attempts)."""
        last_error = None
        for attempt in range(3):
            try:
                return self._attempt(prompt, system_prompt)
            except Exception as e:
                last_error = e
                if self._is_rate_limit(e):
                    if attempt == 0:
                        print(f"  [llm/nebius-classifier] 429 rate limit, pausing 30s...")
                        time.sleep(30)
                        continue
                    else:
                        raise
                if self._is_server_error(e):
                    if attempt < 2:
                        print(f"  [llm/nebius-classifier] Server error attempt {attempt + 1}/3, pausing 5s...")
                        time.sleep(5)
                        continue
                    raise Exception(f"All 3 attempts failed (server error). Last: {str(e)[:100]}")
                if isinstance(e, json.JSONDecodeError):
                    if attempt < 2:
                        print(f"  [llm/nebius-classifier] JSON parse error attempt {attempt + 1}/3, retrying...")
                        continue
                    raise
                raise
        raise last_error

    def call_quick(self, prompt: str, system_prompt: str, timeout: int = 20) -> list[dict]:
        """Lightweight call with no retry on server error."""
        try:
            return self._attempt(prompt, system_prompt)
        except Exception as e:
            if self._is_rate_limit(e):
                print(f"  [llm/nebius-classifier] 429 on quick call, pausing 30s...")
                time.sleep(30)
                return self._attempt(prompt, system_prompt)
            raise

    def call_flash(self, prompt: str, system_prompt: str, timeout: int = 20) -> list[dict]:
        """Fast call for lightweight tasks like group detection."""
        try:
            return self._attempt(prompt, system_prompt)
        except Exception as e:
            if self._is_rate_limit(e):
                print(f"  [llm/nebius-classifier] 429 on flash call, pausing 30s...")
                time.sleep(30)
                return self._attempt(prompt, system_prompt)
            raise


# ── xAI / Grok client (Phase 4) ──────────────────────────────────────

XAI_MIN_INTERVAL = 1  # seconds between requests


class XAIClient:
    """Thread-safe xAI (Grok) client — OpenAI-compatible API."""

    def __init__(self):
        self._client = openai.OpenAI(
            api_key=NEBIUS_API_KEY,
            base_url=NEBIUS_BASE_URL,
            timeout=CLIENT_TIMEOUT,
        )
        self._last_request_time = 0.0
        self._lock = threading.Lock()

    def _wait_rate_limit(self):
        with self._lock:
            now = time.time()
            elapsed = now - self._last_request_time
            if elapsed < XAI_MIN_INTERVAL:
                time.sleep(XAI_MIN_INTERVAL - elapsed)
            self._last_request_time = time.time()

    def _call_raw(self, prompt: str, system_prompt: str) -> list[dict]:
        """Single xAI call. Uses role='system' (NOT 'developer'), max_tokens (NOT max_completion_tokens)."""
        print(f"  [llm/nebius-verifier] Calling {NEBIUS_VERIFY_MODEL}, prompt={len(prompt)} chars...")
        t0 = time.time()
        enhanced_system = system_prompt + '\n\nCRITICAL: Always return a JSON object with key "items" containing an array of results for ALL input items. Format: {"items": [...]}. Even for a single item, wrap it in the items array.'

        response = self._client.chat.completions.create(
            model=NEBIUS_VERIFY_MODEL,
            messages=[
                {"role": "system", "content": enhanced_system},
                {"role": "user", "content": prompt},
            ],
            max_tokens=4096,
            response_format={"type": "json_object"},
            temperature=0,
        )
        elapsed = time.time() - t0
        text = (response.choices[0].message.content or "").strip()
        print(f"  [llm/nebius-verifier] Response received in {elapsed:.1f}s, {len(text)} chars")
        print(f"  [llm/nebius-verifier] Raw response: {text[:200]}")

        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        parsed = json.loads(text)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            for key in ("items", "results", "array", "data"):
                if key in parsed and isinstance(parsed[key], list):
                    return parsed[key]
            return [parsed]
        return [parsed]

    def _call_raw_text(self, prompt: str, system_prompt: str, max_tokens: int = 100) -> str:
        """Single xAI call returning raw text (no JSON parsing). For short extractions."""
        self._wait_rate_limit()
        response = self._client.chat.completions.create(
            model=NEBIUS_VERIFY_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            max_tokens=max_tokens,
            temperature=0,
        )
        return (response.choices[0].message.content or "").strip()

    def call_extract(self, prompt: str, system_prompt: str, max_tokens: int = 100) -> str:
        """Lightweight text extraction call with one retry on error."""
        try:
            return self._call_raw_text(prompt, system_prompt, max_tokens)
        except Exception as e:
            if isinstance(e, openai.RateLimitError):
                print(f"  [llm/nebius-verifier] 429 on extract call, pausing 30s...")
                time.sleep(30)
                return self._call_raw_text(prompt, system_prompt, max_tokens)
            raise

    def call_extract_batch(self, prompt: str, system_prompt: str, max_tokens: int = 4096, timeout: int = 120) -> list[dict]:
        """Batch extraction call with JSON response and custom timeout."""
        self._wait_rate_limit()
        print(f"  [llm/nebius-verifier] Calling {NEBIUS_VERIFY_MODEL} (extract batch), prompt={len(prompt)} chars...")
        t0 = time.time()
        enhanced_system = system_prompt + '\n\nCRITICAL: Return a JSON object {"items": [...]} with one entry per product. Preserve idx field.'

        client = openai.OpenAI(
            api_key=NEBIUS_API_KEY,
            base_url=NEBIUS_BASE_URL,
            timeout=float(timeout),
        )
        response = client.chat.completions.create(
            model=NEBIUS_VERIFY_MODEL,
            messages=[
                {"role": "system", "content": enhanced_system},
                {"role": "user", "content": prompt},
            ],
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
            temperature=0,
        )
        elapsed = time.time() - t0
        text = (response.choices[0].message.content or "").strip()
        print(f"  [llm/nebius-verifier] Extract batch response in {elapsed:.1f}s, {len(text)} chars")

        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        parsed = json.loads(text)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            for key in ("items", "results", "array", "data"):
                if key in parsed and isinstance(parsed[key], list):
                    return parsed[key]
            return [parsed]
        return [parsed]

    def _attempt(self, prompt: str, system_prompt: str) -> list[dict]:
        self._wait_rate_limit()
        return self._call_raw(prompt, system_prompt)

    def call(self, prompt: str, system_prompt: str) -> list[dict]:
        """Call xAI with rate limiting and retry (max 3 attempts)."""
        last_error = None
        for attempt in range(3):
            try:
                return self._attempt(prompt, system_prompt)
            except Exception as e:
                last_error = e
                if isinstance(e, openai.RateLimitError):
                    if attempt == 0:
                        print(f"  [llm/nebius-verifier] 429 rate limit, pausing 30s...")
                        time.sleep(30)
                        continue
                    else:
                        raise
                if isinstance(e, (openai.APITimeoutError, openai.APIConnectionError, openai.InternalServerError)):
                    if attempt < 2:
                        print(f"  [llm/nebius-verifier] Server error attempt {attempt + 1}/3, pausing 5s...")
                        time.sleep(5)
                        continue
                    raise Exception(f"All 3 attempts failed (xAI server error). Last: {str(e)[:100]}")
                if isinstance(e, json.JSONDecodeError):
                    if attempt < 2:
                        print(f"  [llm/nebius-verifier] JSON parse error attempt {attempt + 1}/3, retrying...")
                        continue
                    raise
                raise
        raise last_error


# ── Anthropic / Claude client (Phase 4.5 arbiter) ────────────────────

ANTHROPIC_MIN_INTERVAL = 45  # seconds between requests (Tier 1: 30K input tokens/min, prompts 10-28K)


class AnthropicClient:
    """Thread-safe Anthropic (Claude Sonnet) client."""

    def __init__(self):
        self._client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        self._last_request_time = 0.0
        self._lock = threading.Lock()

    def _wait_rate_limit(self):
        with self._lock:
            now = time.time()
            elapsed = now - self._last_request_time
            if elapsed < ANTHROPIC_MIN_INTERVAL:
                time.sleep(ANTHROPIC_MIN_INTERVAL - elapsed)
            self._last_request_time = time.time()

    def _call_raw(self, prompt: str, system_prompt: str) -> list[dict]:
        """Single Anthropic call. system= is separate param, NOT a message."""
        print(f"  [llm/anthropic] Calling {ANTHROPIC_MODEL}, prompt={len(prompt)} chars...")
        t0 = time.time()

        # Anthropic has no response_format — instruct in system prompt
        enhanced_system = system_prompt + (
            '\n\nCRITICAL: return ONLY a compact JSON array on a single line. '
            'No line breaks, no indentation, no markdown, no ```json, no explanations.'
        )

        response = self._client.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=8192,
            system=enhanced_system,
            messages=[
                {"role": "user", "content": prompt},
            ],
            temperature=0,
        )
        elapsed = time.time() - t0

        # Fix 3: check if response was truncated
        if response.stop_reason == "max_tokens":
            print(f"  [llm/anthropic] WARNING: Anthropic response truncated (max_tokens), retrying...")
            raise json.JSONDecodeError("Response truncated by max_tokens", "", 0)

        text = (response.content[0].text or "").strip()
        print(f"  [llm/anthropic] Response received in {elapsed:.1f}s, {len(text)} chars")
        print(f"  [llm/anthropic] Raw response: {text[:200]}")

        # Fix 4: strip markdown wrapper if Sonnet added it
        text = re.sub(r'^```json?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
        text = text.strip()

        parsed = json.loads(text)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            for key in ("items", "results", "array", "data"):
                if key in parsed and isinstance(parsed[key], list):
                    return parsed[key]
            return [parsed]
        return [parsed]

    def _attempt(self, prompt: str, system_prompt: str) -> list[dict]:
        self._wait_rate_limit()
        return self._call_raw(prompt, system_prompt)

    def call(self, prompt: str, system_prompt: str) -> list[dict]:
        """Call Anthropic with rate limiting and retry (max 3 attempts)."""
        last_error = None
        for attempt in range(3):
            try:
                return self._attempt(prompt, system_prompt)
            except Exception as e:
                last_error = e
                if isinstance(e, anthropic.RateLimitError):
                    if attempt == 0:
                        print(f"  [llm/anthropic] 429 rate limit, pausing 30s...")
                        time.sleep(30)
                        continue
                    else:
                        raise
                if isinstance(e, (anthropic.APITimeoutError, anthropic.APIConnectionError, anthropic.InternalServerError)):
                    if attempt < 2:
                        print(f"  [llm/anthropic] Server error attempt {attempt + 1}/3, pausing 5s...")
                        time.sleep(5)
                        continue
                    raise Exception(f"All 3 attempts failed (Anthropic server error). Last: {str(e)[:100]}")
                if isinstance(e, json.JSONDecodeError):
                    if attempt < 2:
                        print(f"  [llm/anthropic] JSON parse error attempt {attempt + 1}/3, retrying...")
                        continue
                    raise
                raise
        raise last_error
