"""What every generated leaf agent shares: an Azure model on Microsoft Foundry, and the A2A server."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections.abc import Callable
from functools import cache

import httpx
from a2a.types import AgentSkill
from azure.identity import DefaultAzureCredential
from fastapi import FastAPI
from pydantic import BaseModel
from strands import Agent
from strands.models.openai_responses import OpenAIResponsesModel
from strands.multiagent.a2a import A2AServer

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("loop.leaf")

SCOPE = "https://ai.azure.com/.default"

# Foundry's built-in web search. Foundry runs it inside the model call.
web_search = {"type": "web_search"}


@cache
def credential() -> DefaultAzureCredential:
    return DefaultAzureCredential()


async def token() -> str:
    """An Entra token: FOUNDRY_TOKEN, which `loopgen up --docker` takes from `az login`, or this identity's own."""
    return os.environ.get("FOUNDRY_TOKEN") or (await asyncio.to_thread(credential().get_token, SCOPE)).token


class SearchLog(httpx.AsyncByteStream):
    """Passes a streamed reply through and records the web searches in it.

    Strands' Responses model does not report the calls of a built-in tool.
    """

    def __init__(self, stream: httpx.AsyncByteStream, searches: list[str]):
        self.stream, self.searches = stream, searches

    async def __aiter__(self):
        rest = b""
        async for chunk in self.stream:
            *lines, rest = (rest + chunk).split(b"\n")
            for line in lines:
                self.read(line)
            yield chunk
        self.read(rest)

    def read(self, line: bytes) -> None:
        if not line.startswith(b"data:") or b"web_search_call" not in line:
            return
        event = json.loads(line[5:])
        item = event.get("item") or {}
        if event.get("type") != "response.output_item.done" or item.get("type") != "web_search_call":
            return
        action = item.get("action") or {}
        if action.get("type") == "search":
            found = action.get("queries") or [action.get("query", "")]
            self.searches.extend(found)
            log.info("search %r", found)

    async def aclose(self) -> None:
        await self.stream.aclose()


class Foundry(OpenAIResponsesModel):
    """The deployment called `model_id` in the Foundry project, with the web searches it ran kept in `searches`."""

    def __init__(self, model_id: str, builtin_tools: list[dict] | None = None):
        self.searches: list[str] = []
        self._builtin = bool(builtin_tools)
        # The search is required: the model may otherwise answer from memory.
        params = {"tools": builtin_tools, "tool_choice": "required"} if builtin_tools else {}
        super().__init__(model_id=model_id, params=params)

    def _client_args(self) -> dict:
        """The OpenAI client for one request. Strands closes it, and its HTTP client, when the request ends."""

        async def record(response: httpx.Response) -> None:
            response.stream = SearchLog(response.stream, self.searches)

        return {
            "base_url": os.environ["FOUNDRY_PROJECT_ENDPOINT"].rstrip("/") + "/openai/v1",
            "api_key": token,
            "max_retries": 12,  # with the SDK's waits, longer than the minute a rate limit lasts
            "http_client": httpx.AsyncClient(
                timeout=600.0,
                follow_redirects=True,
                headers={"Accept-Encoding": "identity"},  # SearchLog reads the bytes as they arrive
                event_hooks={"response": [record]} if self._builtin else {},
            ),
        }

    async def stream(self, *args, **kwargs):
        """The model's events; with web search, the cited pages are listed at the end of the text."""
        self.client_args = self._client_args()
        sources: list[str] = []
        async for event in super().stream(*args, **kwargs):
            delta = event.get("contentBlockDelta", {}).get("delta", {})
            if "citation" in delta:
                url = delta["citation"]["location"]["web"]["url"]
                if url and url not in sources:
                    sources.append(url)
                continue
            if "contentBlockStop" in event and sources:
                text = "\n\nSources:\n" + "\n".join(f"- {u}" for u in sources)
                yield {"contentBlockDelta": {"delta": {"text": text}}}
                sources = []
            yield event


class RunRequest(BaseModel):
    prompt: str


async def run_once(make_agent: Callable[[str], Agent], prompt: str) -> dict:
    """One prompt through a new agent, with what the evals need to know about the reply."""
    agent, t0 = make_agent(""), time.time()
    result = await agent.invoke_async(prompt)
    return {
        "agent": agent.name,
        "text": str(result).strip(),
        "searches": agent.model.searches,
        "seconds": round(time.time() - t0, 2),
        "usage": dict(result.metrics.accumulated_usage),
    }


def leaf_app(make_agent: Callable[[str], Agent]) -> FastAPI:
    """The agent over A2A at /a2a/app (a new Agent per A2A context), and at /run for evals."""
    url = os.environ.get("APP_URL", f"http://127.0.0.1:{os.environ.get('PORT', '8080')}").rstrip("/")
    card = make_agent("")
    skill = AgentSkill(id=card.name, name=card.name, description=card.description, tags=[card.name])
    app = A2AServer(agent_factory=make_agent, http_url=f"{url}/a2a/app", skills=[skill]).to_fastapi_app()

    @app.get("/health")
    def health():
        return {"status": "ok", "agent": card.name}

    @app.post("/run")
    async def run(req: RunRequest):
        return await run_once(make_agent, req.prompt)

    return app
