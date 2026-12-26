"""What every generated leaf agent shares: an Azure model on Microsoft Foundry, and the A2A server."""

from __future__ import annotations

import logging
import os
import time

from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import add_a2a_routes_to_fastapi, create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from agent_framework import Agent
from agent_framework.a2a import A2AExecutor
from agent_framework.foundry import FoundryChatClient
from azure.core.credentials import AccessToken
from azure.identity.aio import DefaultAzureCredential
from fastapi import FastAPI
from openai.types.responses import Response
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("loop.leaf")

web_search = FoundryChatClient.get_web_search_tool()


class EnvToken:
    """The Entra token in FOUNDRY_TOKEN, which `loopgen up --docker` takes from `az login`."""

    async def get_token(self, *scopes: str, **_) -> AccessToken:
        return AccessToken(os.environ["FOUNDRY_TOKEN"], int(time.time()) + 300)

    async def close(self) -> None:
        pass


def foundry(model: str) -> FoundryChatClient:
    """The model deployment called `model` in the Foundry project, with an Entra identity."""
    chat = FoundryChatClient(
        project_endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
        model=model,
        credential=EnvToken() if os.environ.get("FOUNDRY_TOKEN") else DefaultAzureCredential(),
    )
    chat.client.max_retries = 12  # with the SDK's waits, longer than the minute a rate limit lasts
    return chat


def search_queries(raw) -> list[str]:
    """The web searches behind a reply, from the Foundry responses inside its raw representation."""
    if isinstance(raw, list | tuple):
        return [q for r in raw for q in search_queries(r)]
    if isinstance(raw, Response):
        actions = [i.action for i in raw.output if i.type == "web_search_call"]
        return [q for a in actions if a.type == "search" for q in (getattr(a, "queries", None) or [a.query])]
    inner = getattr(raw, "raw_representation", None)
    return search_queries(inner) if inner is not None else []


class RunRequest(BaseModel):
    prompt: str


async def run_once(agent: Agent, prompt: str) -> dict:
    """One prompt in a session of its own, with what the evals need to know about the reply."""
    t0 = time.time()
    reply = await agent.run(prompt)
    return {
        "agent": agent.name,
        "text": reply.text.strip(),
        "searches": search_queries(reply),
        "seconds": round(time.time() - t0, 2),
        "usage": {k: v for k, v in (reply.usage_details or {}).items() if isinstance(v, int)},
    }


def leaf_app(agent: Agent) -> FastAPI:
    """The agent over A2A at /a2a/app (a new session per request), and at /run for evals."""
    url = os.environ.get("APP_URL", f"http://127.0.0.1:{os.environ.get('PORT', '8080')}").rstrip("/")
    card = AgentCard(
        name=agent.name,
        description=agent.description,
        version="1.0.0",
        default_input_modes=["text"],
        default_output_modes=["text"],
        capabilities=AgentCapabilities(streaming=False),
        supported_interfaces=[AgentInterface(url=f"{url}/a2a/app/", protocol_binding="JSONRPC", protocol_version="1.0")],
        skills=[AgentSkill(id=agent.name, name=agent.name, description=agent.description, tags=[agent.name])],
    )
    handler = DefaultRequestHandler(agent_executor=A2AExecutor(agent), task_store=InMemoryTaskStore(), agent_card=card)
    a2a = FastAPI()
    add_a2a_routes_to_fastapi(
        a2a,
        agent_card_routes=create_agent_card_routes(card),
        jsonrpc_routes=create_jsonrpc_routes(handler, "/"),
    )
    app = FastAPI()
    app.mount("/a2a/app", a2a)

    @app.get("/health")
    def health():
        return {"status": "ok", "agent": agent.name}

    @app.post("/run")
    async def run(req: RunRequest):
        return await run_once(agent, req.prompt)

    return app
