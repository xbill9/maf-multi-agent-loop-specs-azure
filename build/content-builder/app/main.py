"""Serves the generated agent: A2A at /a2a/app, plain JSON at /run."""

from app.agent import agent
from app.leaf import leaf_app

app = leaf_app(agent)
