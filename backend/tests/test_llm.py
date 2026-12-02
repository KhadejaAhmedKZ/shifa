"""Tests for the Claude + Gemini router (backend/ai/llm.py).

No network and no API keys needed: both providers are replaced with stand-ins.
Run from the project root:  .venv/bin/python -m unittest discover -s backend/tests -v
"""
import asyncio
import types
import unittest

import anthropic
import httpx2

from backend.ai import llm
from backend.ai.llm import HybridAI, _parse_json


def reply(text="", stop="end_turn"):
    return types.SimpleNamespace(
        stop_reason=stop,
        stop_details=None,
        content=[types.SimpleNamespace(type="thinking", thinking=""), types.SimpleNamespace(type="text", text=text)],
    )


class FakeClaude:
    """Stands in for AsyncAnthropic: returns (or raises) queued results and records requests."""

    def __init__(self, *results):
        self.results = list(results)
        self.requests = []
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.requests.append(kwargs)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeGemini:
    def __init__(self, online=True):
        self.calls = []
        self._online = online

    @property
    def online(self):
        return self._online

    async def generate(self, prompt, system_instruction="", temperature=0.4):
        self.calls.append(("generate", prompt))
        return "gemini text"

    async def generate_json(self, prompt, system_instruction="", temperature=0.1):
        self.calls.append(("generate_json", prompt))
        return {"from": "gemini"}

    async def analyze_image(self, image_bytes, mime_type, prompt, system_instruction="", temperature=0.3):
        self.calls.append(("analyze_image", prompt))
        return "gemini vision"


def api_error(cls, status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(status, request=request)
    return cls("boom", response=response, body=None)


class HybridAITests(unittest.TestCase):
    def setUp(self):
        self.gemini = FakeGemini()
        self._real_gemini = llm.gemini
        llm.gemini = self.gemini

    def tearDown(self):
        llm.gemini = self._real_gemini

    def make(self, *claude_results, claude=True):
        ai = HybridAI()
        ai._claude = FakeClaude(*claude_results) if claude else None
        return ai

    def run_(self, coro):
        return asyncio.run(coro)

    def test_text_goes_to_claude_first(self):
        ai = self.make(reply("hello from claude"))
        self.assertEqual(self.run_(ai.generate("hi", "be kind")), "hello from claude")
        self.assertEqual(self.gemini.calls, [])
        req = ai._claude.requests[0]
        self.assertEqual(req["model"], ai.claude_model)
        self.assertNotIn("temperature", req)  # current Claude models reject sampling params
        self.assertEqual(req["fallbacks"], "default")
        self.assertIn("server-side-fallback-2026-07-01", req["betas"])

    def test_refusal_falls_back_to_gemini(self):
        ai = self.make(reply("", stop="refusal"))
        self.assertEqual(self.run_(ai.generate("x")), "gemini text")

    def test_rate_limit_and_server_errors_fall_back(self):
        for err in (api_error(anthropic.RateLimitError, 429), api_error(anthropic.InternalServerError, 500)):
            self.gemini.calls.clear()
            ai = self.make(err)
            self.assertEqual(self.run_(ai.generate("x")), "gemini text")
            self.assertEqual(len(self.gemini.calls), 1)

    def test_no_claude_key_uses_gemini(self):
        ai = self.make(claude=False)
        self.assertEqual(self.run_(ai.generate("x")), "gemini text")
        self.assertEqual(ai.status()["text"], "gemini")

    def test_json_from_fenced_claude_reply(self):
        ai = self.make(reply('```json\n{"route": ["clinical"], "urgent": false}\n```'))
        self.assertEqual(self.run_(ai.generate_json("route")), {"route": ["clinical"], "urgent": False})

    def test_non_json_claude_reply_falls_back_to_gemini_json(self):
        ai = self.make(reply("Sorry, here is some prose instead."))
        self.assertEqual(self.run_(ai.generate_json("route")), {"from": "gemini"})

    def test_images_go_to_gemini_first(self):
        ai = self.make()
        self.assertEqual(self.run_(ai.analyze_image(b"\x89PNG", "image/png", "what is this")), "gemini vision")
        self.assertEqual(ai._claude.requests, [])

    def test_nothing_configured_returns_offline_message(self):
        self.gemini._online = False
        ai = self.make(claude=False)
        self.assertFalse(ai.online)
        self.assertTrue(self.run_(ai.generate("x")).startswith("[offline]"))

    def test_parse_json_helper(self):
        self.assertEqual(_parse_json('{"a": 1}'), {"a": 1})
        self.assertEqual(_parse_json('Answer: {"a": 2} done'), {"a": 2})
        self.assertIsNone(_parse_json("no json"))
        self.assertIsNone(_parse_json("[1, 2]"))


if __name__ == "__main__":
    unittest.main()
