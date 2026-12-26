"""The orchestrator's runtime: a pipeline of steps and loops as one Agent Framework workflow over A2A agents.

The generated app/agent.py declares a Pipeline. `Pipeline.next_agent` is the control
flow, in one pure function; each workflow edge is open only when its target is the next
agent. The message passed along the edges is a Progress: the task, who has run, and
each agent's latest reply.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import suppress
from dataclasses import dataclass, field
from itertools import pairwise

import httpx
from a2a.client import A2ACardResolver
from a2a.types import TaskState
from agent_framework import Executor, WorkflowBuilder, WorkflowContext, handler
from agent_framework.a2a import A2AAgent
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("loop.pipeline")

CARD_PATH = "/.well-known/agent-card.json"
FAILED_STATES = (TaskState.TASK_STATE_FAILED, TaskState.TASK_STATE_REJECTED, TaskState.TASK_STATE_CANCELED)


# --------------------------------------------------------------------------- the declaration


@dataclass(frozen=True)
class ExitWhen:
    """Ends a loop when the JSON reply saved under `state` has `field` equal to `equals`."""

    state: str
    field: str
    equals: str

    def met(self, text: str) -> bool:
        try:
            value, _ = json.JSONDecoder().raw_decode(text[text.index("{") :])
        except ValueError:
            return False
        return isinstance(value, dict) and str(value.get(self.field, "")).lower() == self.equals.lower()


@dataclass(frozen=True)
class Loop:
    """Agents run in order, again and again, until exit_when is met or max_iterations is reached."""

    name: str
    agents: tuple[str, ...]
    max_iterations: int
    exit_when: ExitWhen | None = None


@dataclass(frozen=True)
class Pipeline:
    name: str
    description: str
    steps: tuple[Loop | str, ...]
    saves: dict[str, str]  # state key -> the agent whose reply it holds
    cards: dict[str, str]  # agent -> its agent card URL

    def _agents(self, step: Loop | str) -> tuple[str, ...]:
        return step.agents if isinstance(step, Loop) else (step,)

    @property
    def entry(self) -> str:
        return self._agents(self.steps[0])[0]

    @property
    def max_turns(self) -> int:
        return sum(len(s.agents) * s.max_iterations if isinstance(s, Loop) else 1 for s in self.steps)

    def next_agent(self, order: list[str], replies: dict[str, str]) -> str | None:
        """Who runs after the agents in `order`, given each one's latest reply; None at the end.

        A loop that uses up max_iterations hands over to the next step, as ADK's LoopAgent does.
        """
        if not order:
            return self.entry
        last = order[-1]
        i = next(n for n, s in enumerate(self.steps) if last in self._agents(s))
        step = self.steps[i]
        if isinstance(step, Loop):
            pos = step.agents.index(last)
            if pos + 1 < len(step.agents):
                return step.agents[pos + 1]
            if not self.exited(step, replies) and order.count(last) < step.max_iterations:
                return step.agents[0]
        return self._agents(self.steps[i + 1])[0] if i + 1 < len(self.steps) else None

    def exited(self, loop: Loop, replies: dict[str, str]) -> bool:
        """Whether the loop's exit condition holds."""
        ex = loop.exit_when
        return ex is not None and ex.met(replies.get(self.saves[ex.state], ""))

    def edges(self) -> list[tuple[str, str]]:
        """Every hand-over the declaration allows."""
        out = []
        for i, step in enumerate(self.steps):
            agents = self._agents(step)
            out += pairwise(agents)
            if isinstance(step, Loop) and step.max_iterations > 1:
                out.append((agents[-1], agents[0]))
            if i + 1 < len(self.steps):
                out.append((agents[-1], self._agents(self.steps[i + 1])[0]))
        return out

    def prompt(self, progress: Progress) -> str:
        """The task, then the latest reply of every agent so far under its state key from the spec."""
        labels = {agent: key for key, agent in self.saves.items()}
        parts = [f"{labels.get(a, a)}:\n{text}" for a, text in progress.replies.items()]
        return "\n\n".join([progress.task, *parts])

    def workflow(self, agents: dict[str, RemoteAgent]):
        """The Agent Framework workflow over the remote agents."""
        turns = {name: Turn(self, agent) for name, agent in agents.items()}

        def opens(target: str):
            return lambda p: self.next_agent(p.order, p.replies) == target

        b = WorkflowBuilder(name=self.name, start_executor=turns[self.entry], max_iterations=self.max_turns + 1)
        for a, z in self.edges():
            b.add_edge(turns[a], turns[z], condition=opens(z))
        return b.build()

    async def run(self, prompt: str) -> AsyncIterator[dict]:
        """Run the pipeline; yield a dict per agent turn, then one for the outcome."""
        t0, started = time.time(), {}
        progress = None
        agents = {name: RemoteAgent(name, url) for name, url in self.cards.items()}
        try:
            async for ev in self.workflow(agents).run(Progress(prompt), stream=True):
                if ev.type == "executor_invoked":
                    started[ev.executor_id] = time.time()
                elif ev.type == "output":
                    progress, node = ev.data, ev.data.order[-1]
                    turn = {
                        "type": "turn",
                        "agent": node,
                        "round": progress.order.count(node),
                        "seconds": round(time.time() - started[node], 2),
                        "text": progress.replies[node],
                    }
                    log.info("%s round %d, %.1f s", node, turn["round"], turn["seconds"])
                    yield turn
            if progress is None or self.next_agent(progress.order, progress.replies) is not None:
                raise RuntimeError(f"workflow stopped early, after {progress and progress.order}")
            order, replies = progress.order, progress.replies
            loops = {
                s.name: {"rounds": order.count(s.agents[-1]), "exited": self.exited(s, replies)}
                for s in self.steps
                if isinstance(s, Loop)
            }
            yield {
                "type": "result",
                "agent": order[-1],
                "order": order,
                "loops": loops,
                "seconds": round(time.time() - t0, 2),
                "text": replies[order[-1]],
            }
        finally:
            for agent in agents.values():
                await agent.http.aclose()


# --------------------------------------------------------------------------- the workflow's parts


@dataclass(frozen=True)
class Progress:
    """The workflow's message: what has happened so far."""

    task: str
    order: list[str] = field(default_factory=list)
    replies: dict[str, str] = field(default_factory=dict)

    def add(self, agent: str, reply: str) -> Progress:
        return Progress(self.task, [*self.order, agent], {**self.replies, agent: reply})


class Turn(Executor):
    """One agent's place in the workflow: ask it, record the reply, pass the progress on."""

    def __init__(self, pipeline: Pipeline, agent: RemoteAgent):
        super().__init__(id=agent.name)
        self.pipeline, self.agent = pipeline, agent

    @handler
    async def take(self, progress: Progress, ctx: WorkflowContext[Progress, Progress]) -> None:
        after = progress.add(self.id, await self.agent.ask(self.pipeline.prompt(progress)))
        await ctx.yield_output(after)
        if self.pipeline.next_agent(after.order, after.replies) is not None:
            await ctx.send_message(after)


# --------------------------------------------------------------------------- remote agents


class RemoteAgent:
    """A leaf agent over A2A, for one pipeline run. A failed or empty remote call raises, so the run stops there."""

    def __init__(self, name: str, card_url: str, timeout: float = 600.0):
        self.name, self.base = name, card_url.removesuffix(CARD_PATH)
        self.http = httpx.AsyncClient(follow_redirects=True, timeout=timeout)
        self.agent: A2AAgent | None = None

    async def ask(self, prompt: str) -> str:
        if self.agent is None:
            card = await A2ACardResolver(self.http, self.base).get_agent_card()
            self.agent = A2AAgent(name=self.name, agent_card=card, http_client=self.http)
        reply = await self.agent.run(prompt)
        # For a failed task A2AAgent returns ordinary text, so read the state from the A2A task itself.
        for raw in reply.raw_representation or []:
            state = getattr(getattr(raw, "status", None), "state", None)
            if state in FAILED_STATES:
                raise RuntimeError(f"{self.name}: {TaskState.Name(state)} (see that service's log)")
        if not reply.text.strip():
            raise RuntimeError(f"{self.name}: empty reply (see that service's log)")
        return reply.text.strip()


# --------------------------------------------------------------------------- server


class RunRequest(BaseModel):
    prompt: str


def pipeline_app(pipeline: Pipeline) -> FastAPI:
    app = FastAPI(title=pipeline.name, description=pipeline.description)

    @app.get("/health")
    def health():
        return {"status": "ok", "agent": pipeline.name}

    @app.post("/run")
    async def run(req: RunRequest):
        async def lines():
            with suppress(GeneratorExit):
                try:
                    async for ev in pipeline.run(req.prompt):
                        yield json.dumps(ev) + "\n"
                except Exception as e:  # the 200 is already sent; report it as the last line
                    log.exception("pipeline failed")
                    yield json.dumps({"type": "error", "error": str(e)}) + "\n"

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    return app
