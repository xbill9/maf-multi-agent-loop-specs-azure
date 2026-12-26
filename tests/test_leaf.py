"""Offline: each generated leaf agent, through its framework's Foundry client, with the HTTP call faked."""

import asyncio
import json
import os
import runpy
import unittest
from unittest import mock

import httpx2

from tests.built import ROOT

from app import leaf  # isort: skip

ENDPOINT = "https://foundry.test/api/projects/p"


def body(text, query=None):
    search = {"type": "web_search_call", "id": "ws1", "status": "completed", "action": {"type": "search", "query": query}}
    message = {
        "type": "message", "id": "m1", "role": "assistant", "status": "completed",
        "content": [{"type": "output_text", "text": text, "annotations": []}],
    }  # fmt: skip
    return {
        "id": "r1", "object": "response", "created_at": 1, "status": "completed", "model": "m", "tools": [],
        "tool_choice": "auto", "parallel_tool_calls": True, "output": [*([search] if query else []), message],
    }  # fmt: skip


def ask(project, reply):
    """The generated agent's reply, and the request it sent to Foundry."""
    sent = []

    async def send(self, request, **_):
        sent.append(request)
        return httpx2.Response(200, json=reply, request=request)

    env = {"FOUNDRY_PROJECT_ENDPOINT": ENDPOINT, "FOUNDRY_TOKEN": "t0"}
    with mock.patch.dict(os.environ, env), mock.patch.object(httpx2.AsyncClient, "send", send):
        ns = runpy.run_path(str(ROOT / f"build/{project}/app/agent.py"))
        out = asyncio.run(leaf.run_once(ns["agent"], "topic"))
    assert len(sent) == 1, sent
    assert str(sent[0].url).startswith(ENDPOINT) and sent[0].headers["Authorization"] == "Bearer t0"
    return out, json.loads(sent[0].content)


class LeafTest(unittest.TestCase):
    def test_judge_uses_the_response_schema(self):
        verdict = '{"status": "pass", "feedback": "ok"}'
        reply, request = ask("judge", body(verdict))
        self.assertEqual(reply["text"], verdict)
        self.assertEqual(request["text"]["format"]["type"], "json_schema")
        self.assertIn("status", request["text"]["format"]["schema"]["properties"])
        self.assertFalse(request.get("tools"))
        self.assertIn("strict editor", json.dumps(request))

    def test_researcher_must_search_and_its_queries_are_kept(self):
        reply, request = ask("researcher", body("facts", "tokyo population"))
        self.assertEqual(reply["searches"], ["tokyo population"])
        self.assertEqual([t["type"] for t in request["tools"]], ["web_search"])
        self.assertEqual(request["tool_choice"], "required")

    def test_rate_limits_are_retried(self):
        with mock.patch.dict(os.environ, FOUNDRY_PROJECT_ENDPOINT=ENDPOINT, FOUNDRY_TOKEN="t0"):
            self.assertEqual(leaf.foundry("m").client.max_retries, 12)

    def test_no_search(self):
        reply, _ = ask("researcher", body("facts"))
        self.assertEqual(reply["searches"], [])


if __name__ == "__main__":
    unittest.main()
