"""Sanadi AI's model router: Claude + Gemini working together.

Every agent and route calls one shared object, ``ai``, with the same three
methods the old Gemini wrapper had (``generate``, ``generate_json``,
``analyze_image``). Behind it:

* **Claude** (Anthropic) answers text and reasoning: chat, the care
  coordinator, check-in explanations, the AI Coach, doctor summaries.
* **Gemini** (Google) analyses photos (meals, body/skin images), where it is
  fast and cheap.
* Each one is the automatic backup of the other: if the first choice has no
  key, is rate-limited, times out or declines, the request is retried on the
  other provider, so the app keeps answering.

Configure with ANTHROPIC_API_KEY and GEMINI_API_KEY in .env. With only one key
set, everything runs on that provider. With neither, the app uses its built-in
offline replies.
"""
from __future__ import annotations

import json
import logging
import re

import time

from backend.ai import privacy
from backend.ai.gemini_client import gemini
from backend.ai.lazy import LazyClient, preload
from backend.config import settings
from backend.utils.language import instruction as lang_instruction

logger = logging.getLogger("sanadi.llm")

_OFFLINE = "[offline] No AI provider is configured."
# Replies that mean "this provider failed" — try the other one instead.
_GEMINI_FAILURES = ("[offline]", "I'm having trouble reaching", "I couldn't analyze that image")


CLAUDE_PAUSE_SECONDS = 30 * 60


class HybridAI:
    def __init__(self) -> None:
        self.claude_model = settings.claude_model
        self._claude = None  # an anthropic.AsyncAnthropic, built on first use
        if settings.anthropic_api_key:
            self._claude = LazyClient(self._build_claude)
        else:
            logger.warning("ANTHROPIC_API_KEY not set — text answers will use Gemini only.")

        self._claude_paused_until = 0.0  # set when credit runs out or the key is refused

    @staticmethod
    def _build_claude():
        import anthropic

        # The SDK retries 408/409/429/5xx itself; keep it short so a slow
        # provider falls back to Gemini instead of making the user wait.
        return anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, timeout=60.0, max_retries=1)

    def preload(self) -> None:
        preload(self._claude, gemini._client)

    # ---------- status ----------
    @property
    def claude_online(self) -> bool:
        return self._claude is not None and time.monotonic() >= self._claude_paused_until

    def note_claude_error(self, exc: Exception) -> None:
        """Out of credit or key refused: stop trying Claude for a while so Gemini answers at once."""
        msg = str(getattr(exc, "message", "") or exc).lower()
        status = getattr(exc, "status_code", None)
        billing = any(w in msg for w in ("credit balance", "billing", "insufficient", "quota", "payment"))
        if status in (401, 402, 403) or billing:
            self._claude_paused_until = time.monotonic() + CLAUDE_PAUSE_SECONDS
            logger.error("Claude unavailable (%s) — Gemini takes over for %d min.", status, CLAUDE_PAUSE_SECONDS // 60)

    @property
    def gemini_online(self) -> bool:
        return gemini.online

    @property
    def online(self) -> bool:
        return self.claude_online or self.gemini_online

    def status(self) -> dict:
        return {
            "claude": "online" if self.claude_online else "offline",
            "gemini": "online" if self.gemini_online else "offline",
            "claude_model": self.claude_model if self.claude_online else None,
            "text": "claude" if self.claude_online else ("gemini" if self.gemini_online else "offline"),
            "vision": "gemini" if self.gemini_online else ("claude" if self.claude_online else "offline"),
        }

    # ---------- Claude ----------
    async def _claude_text(self, content, system: str, effort: str = "low") -> str | None:
        """One Claude request. Returns the reply text, or None to fall back."""
        if not self.claude_online:
            return None
        import anthropic  # slow to load, so not at start-up

        system_text = ((system or "") + lang_instruction()).strip()
        try:
            response = await self._claude.beta.messages.create(
                model=self.claude_model,
                max_tokens=16000,
                system=system_text or anthropic.omit,
                messages=[{"role": "user", "content": content}],
                # Patient-facing replies should feel quick: low effort keeps
                # thinking short. Raise it for harder routes if needed.
                output_config={"effort": effort},
                # If a safety classifier declines, the API retries the same
                # request on a suitable fallback model within the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as exc:
            logger.error("Claude rejected the API key — check ANTHROPIC_API_KEY.")
            self.note_claude_error(exc)
            return None
        except anthropic.RateLimitError:
            logger.warning("Claude rate-limited — falling back to Gemini.")
            return None
        except anthropic.APIStatusError as exc:
            logger.warning("Claude error %s — falling back to Gemini.", exc.status_code)
            self.note_claude_error(exc)
            return None
        except anthropic.APIConnectionError:
            logger.warning("Claude unreachable — falling back to Gemini.")
            return None

        if response.stop_reason == "refusal":
            logger.info("Claude declined (category=%s) — falling back to Gemini.",
                        getattr(response.stop_details, "category", None))
            return None
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        return text or None

    # ---------- public API (same shape as the old Gemini wrapper) ----------
    # Item 20: every public method masks names/contact details/IDs before the
    # request leaves and restores them in the reply.
    @staticmethod
    def _masked(prompt: str, system_instruction: str):
        red = privacy.current()
        return red, red.mask(prompt), red.mask(system_instruction or "") + privacy.PLACEHOLDER_NOTE

    async def generate(self, prompt: str, system_instruction: str = "", temperature: float = 0.4) -> str:
        red, prompt, system_instruction = self._masked(prompt, system_instruction)
        return red.unmask(await self._generate(prompt, system_instruction, temperature))

    async def _generate(self, prompt: str, system_instruction: str = "", temperature: float = 0.4) -> str:
        """Free-text answer. Claude first, Gemini as backup.

        ``temperature`` is accepted for compatibility; Claude's current models
        don't take it, and Gemini still uses it on the fallback path.
        """
        text = await self._claude_text(prompt, system_instruction)
        if text:
            return text
        if self.gemini_online:
            return await gemini.generate(prompt, system_instruction, temperature)
        if self.claude_online:
            return "I'm having trouble reaching my knowledge service right now. Please try again shortly."
        return _OFFLINE

    async def generate_json(self, prompt: str, system_instruction: str = "", temperature: float = 0.1) -> dict:
        red, prompt, system_instruction = self._masked(prompt, system_instruction)
        return red.unmask_obj(await self._generate_json(prompt, system_instruction, temperature))

    async def _generate_json(self, prompt: str, system_instruction: str = "", temperature: float = 0.1) -> dict:
        """A parsed JSON object, or {} if neither provider produced valid JSON."""
        json_rule = (
            "\nReturn ONLY one valid JSON object — no markdown fences, no text before or after it."
        )
        text = await self._claude_text(prompt, (system_instruction or "") + json_rule)
        if text:
            parsed = _parse_json(text)
            if parsed is not None:
                return parsed
            logger.warning("Claude returned non-JSON; trying Gemini.")
        if self.gemini_online:
            return await gemini.generate_json(prompt, system_instruction, temperature)
        return {}

    async def analyze_image(self, image_bytes: bytes, mime_type: str, prompt: str,
                            system_instruction: str = "", temperature: float = 0.3) -> str:
        # The text around the photo is masked; the photo itself is sent as taken.
        red, prompt, system_instruction = self._masked(prompt, system_instruction)
        return red.unmask(await self._analyze_image(image_bytes, mime_type, prompt, system_instruction, temperature))

    async def _analyze_image(self, image_bytes: bytes, mime_type: str, prompt: str,
                             system_instruction: str = "", temperature: float = 0.3) -> str:
        """Image + prompt. Gemini first (fast, cheap vision), Claude as backup."""
        if self.gemini_online:
            out = await gemini.analyze_image(image_bytes, mime_type, prompt, system_instruction, temperature)
            if out and not out.startswith(_GEMINI_FAILURES):
                return out
        if self.claude_online and mime_type in ("image/jpeg", "image/png", "image/gif", "image/webp"):
            import base64

            content = [
                {"type": "image", "source": {"type": "base64", "media_type": mime_type,
                                             "data": base64.standard_b64encode(image_bytes).decode()}},
                {"type": "text", "text": prompt},
            ]
            text = await self._claude_text(content, system_instruction)
            if text:
                return text
        return "I couldn't analyze that image right now. Please try again shortly."


def _parse_json(text: str) -> dict | None:
    """Parse a JSON object from a model reply, tolerating ```json fences."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.S)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return value if isinstance(value, dict) else None


# Shared singleton used by every agent and route.
ai = HybridAI()
