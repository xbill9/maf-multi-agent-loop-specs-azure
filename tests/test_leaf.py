"""Offline: each generated leaf agent through Strands' Responses model, against a fake Foundry endpoint on 127.0.0.1."""

import asyncio
import json
import os
import runpy
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from tests.built import ROOT

from app import leaf  # isort: skip

USAGE = {
    "input_tokens": 1,
    "output_tokens": 1,
    "total_tokens": 2,
    "input_tokens_details": {"cached_tokens": 0},
    "output_tokens_details": {"reasoning_tokens": 0},
}


def text(part):
    return {"type": "response.output_text.delta", "delta": part, "item_id": "m1", "output_index": 1, "content_index": 0}


def cite(url):
    note = {"type": "url_citation", "url": url, "title": "t", "start_index": 0, "end_index": 1}
    return {"type": "response.output_text.annotation.added", "annotation": note, "item_id": "m1", "output_index": 1,
            "content_index": 0, "annotation_index": 0}  # fmt: skip


def searched(**action):
    item = {"type": "web_search_call", "id": "w1", "status": "completed", "action": action}
    return {"type": "response.output_item.done", "item": item, "output_index": 0}


def function_call(name, arguments):
    item = {"type": "function_call", "id": "f1", "call_id": "c1", "name": name, "arguments": ""}
    return [
        {"type": "response.output_item.added", "item": item, "output_index": 0},
        {
            "type": "response.function_call_arguments.done",
            "item_id": "f1",
            "output_index": 0,
            "name": name,
            "arguments": arguments,
        },
    ]


def ask(project, *events):
    """The generated agent's reply, and every request it sent to Foundry."""
    seen = []
    done = {"type": "response.completed", "response": {"id": "r1", "object": "response", "output": [], "usage": USAGE}}
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in (*events, done)).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers["Authorization"], sent))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            for i in range(0, len(body), 50):  # events are split across chunks
                self.wfile.write(body[i : i + 50])
                self.wfile.flush()

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = {"FOUNDRY_PROJECT_ENDPOINT": f"http://127.0.0.1:{server.server_port}/api/projects/p", "FOUNDRY_TOKEN": "entra"}
    try:
        with mock.patch.dict(os.environ, env):
            ns = runpy.run_path(str(ROOT / f"build/{project}/app/agent.py"))
            return asyncio.run(leaf.run_once(ns["make_agent"], "topic")), seen
    finally:
        server.shutdown()
        server.server_close()


class LeafTest(unittest.TestCase):
    def test_grounded_reply_is_one_call_with_its_sources(self):
        reply, requests = ask(
            "researcher",
            searched(type="search", queries=["tokyo population", "tokyo 2020 census"]),
            searched(type="open_page", url="https://example.org"),
            text("Tokyo had 14 million "),
            cite("https://example.org"),
            text("people."),
            cite("https://example.org"),
        )
        self.assertEqual(reply["text"], "Tokyo had 14 million people.\n\nSources:\n- https://example.org")
        self.assertEqual(reply["searches"], ["tokyo population", "tokyo 2020 census"])
        self.assertEqual(len(requests), 1)
        path, auth, sent = requests[0]
        self.assertEqual((path, auth), ("/api/projects/p/openai/v1/responses", "Bearer entra"))
        self.assertEqual(
            (sent["model"], sent["tools"], sent["tool_choice"]), ("gpt-5.4-mini", [{"type": "web_search"}], "required")
        )

    def test_no_search(self):
        reply, _ = ask("researcher", text("facts"))
        self.assertEqual((reply["text"], reply["searches"]), ("facts", []))

    def test_judge_reply_is_the_verdict_json(self):
        verdict = {"status": "pass", "feedback": "ok"}
        reply, requests = ask("judge", *function_call("JudgeFeedback", json.dumps(verdict)))
        self.assertEqual(json.loads(reply["text"]), verdict)
        self.assertIn("strict editor", requests[0][2]["instructions"])


if __name__ == "__main__":
    unittest.main()
