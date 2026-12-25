"""The Azure side of strands.yaml: the Foundry project and its model, and the agents on Azure Container Apps."""

from __future__ import annotations

import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor


def az(*args: str, check: bool = True):
    res = subprocess.run(["az", *args, "-o", "json", "--only-show-errors"], text=True, capture_output=True, check=False)
    if res.returncode:
        if check:
            raise SystemExit(f"az {' '.join(args[:4])} failed:\n{res.stderr[-3000:]}")
        return None
    return json.loads(res.stdout) if res.stdout.strip() else {}


def account(cfg: dict) -> str:
    """The Foundry account's name, which has to be unique in Azure: the project plus part of the subscription id."""
    return f"{cfg['project']}-foundry-{az('account', 'show')['id'].replace('-', '')[:8]}"


def endpoint(cfg: dict) -> str:
    return (
        os.environ.get("FOUNDRY_PROJECT_ENDPOINT")
        or f"https://{account(cfg)}.services.ai.azure.com/api/projects/{cfg['project']}"
    )


def token() -> str:
    """An Entra token for Foundry from `az login`, for containers, which have no az. Azure sets its lifetime."""
    return az("account", "get-access-token", "--scope", "https://ai.azure.com/.default")["accessToken"]


def make_foundry(cfg: dict) -> None:
    """Create what is missing; the signed-in user gets the Foundry User role on the account."""
    group, where, name, project = cfg["resource_group"], cfg["location"], account(cfg), cfg["project"]
    on = ["-g", group, "-n", name]
    cog = ["cognitiveservices", "account"]
    az("group", "create", "-n", group, "-l", where)
    if not az(*cog, "show", *on, check=False):
        az(*cog, "create", *on, "-l", where, "--kind", "AIServices", "--sku", "S0", "--custom-domain", name,
           "--allow-project-management", "--yes")  # fmt: skip
    if not az(*cog, "project", "show", *on, "--project-name", project, check=False):
        az(*cog, "project", "create", *on, "--project-name", project, "-l", where)
    for model, d in cfg["deployments"].items():
        # Creates the deployment, or updates its version and capacity.
        az(*cog, "deployment", "create", *on, "--deployment-name", model, "--model-name", model,
           "--model-version", d["version"], "--model-format", "OpenAI",
           "--sku-name", d["sku"], "--sku-capacity", str(d["capacity"]))  # fmt: skip
        print(f"{model} {d['version']} on {name}")
    az("role", "assignment", "create", "--assignee-object-id", az("ad", "signed-in-user", "show")["id"],
       "--assignee-principal-type", "User", "--role", "Foundry User", "--scope", az(*cog, "show", *on)["id"])  # fmt: skip
    print(f"endpoint {endpoint(cfg)}")


# --------------------------------------------------------------------------- Azure Container Apps

API = "2025-07-01"
ARM = "https://management.azure.com"


class ContainerApps:
    """The agents on Azure Container Apps, in a resource group of their own.

    The leaves have internal ingress: only apps in the same environment reach them. The orchestrator
    has external ingress limited to the caller's IP address, and has no other authentication.
    """

    def __init__(self, cfg: dict, foundry: dict, orchestrator: str):
        self.cfg, self.foundry, self.orchestrator = cfg, foundry, orchestrator
        self.group, self.where = cfg["resource_group"], cfg["location"]
        self.env, self.identity = f"{foundry['project']}-env", f"{foundry['project']}-agents"
        self.sub = az("account", "show")["id"]
        self.registry = f"{foundry['project'].replace('-', '')}{self.sub.replace('-', '')[:8]}"
        self.scope = f"/subscriptions/{self.sub}/resourceGroups/{self.group}"

    def app_name(self, agent: str) -> str:
        return agent.replace("_", "-")

    def model_scope(self) -> str:
        return az("cognitiveservices", "account", "show", "-g", self.foundry["resource_group"], "-n", account(self.foundry))["id"]

    def url(self, agent: str, domain: str) -> str:
        return f"https://{self.app_name(agent)}{'' if agent == self.orchestrator else '.internal'}.{domain}"

    def body(self, agent: str, image: str, domain: str, identity: dict, leaves: list[str], caller: str) -> dict:
        """The whole app in one request, so the orchestrator never has ingress without its IP rule."""
        env = {
            "APP_URL": self.url(agent, domain),
            "FOUNDRY_PROJECT_ENDPOINT": endpoint(self.foundry),
            "AZURE_CLIENT_ID": identity["clientId"],
        }
        ingress = {"external": False, "targetPort": 8080, "transport": "auto", "allowInsecure": False}
        if agent == self.orchestrator:
            env = {f"{n.upper()}_AGENT_CARD_URL": f"{self.url(n, domain)}/a2a/app/.well-known/agent-card.json" for n in leaves}
            rule = {"name": "caller", "action": "Allow", "ipAddressRange": f"{caller}/32"}
            ingress |= {"external": True, "ipSecurityRestrictions": [rule]}
        return {
            "location": self.where,
            "identity": {"type": "UserAssigned", "userAssignedIdentities": {identity["id"]: {}}},
            "properties": {
                "environmentId": f"{self.scope}/providers/Microsoft.App/managedEnvironments/{self.env}",
                "configuration": {
                    "activeRevisionsMode": "Single",
                    "ingress": ingress,
                    "registries": [{"server": f"{self.registry}.azurecr.io", "identity": identity["id"]}],
                },
                "template": {
                    "containers": [
                        {
                            "name": self.app_name(agent),
                            "image": image,
                            "resources": {"cpu": self.cfg["cpu"], "memory": self.cfg["memory"]},
                            "env": [{"name": k, "value": v} for k, v in env.items()],
                        }
                    ],
                    # One replica at most: a leaf keeps its A2A tasks in memory.
                    "scale": {"minReplicas": self.cfg["min_replicas"], "maxReplicas": 1},
                },
            },
        }

    def base(self) -> tuple[str, dict]:
        """Registry, environment and identity; the identity may pull images and call the model."""
        az("group", "create", "-n", self.group, "-l", self.where)
        on = ["-g", self.group, "-l", self.where]
        with ThreadPoolExecutor() as pool:
            registry = pool.submit(az, "acr", "create", *on, "-n", self.registry, "--sku", "Basic", "--admin-enabled", "false")
            environment = pool.submit(az, "containerapp", "env", "create", *on, "-n", self.env, "--logs-destination", "none")
            identity = az("identity", "create", *on, "-n", self.identity)
            for role, scope in (("AcrPull", registry.result()["id"]), ("Foundry User", self.model_scope())):
                az("role", "assignment", "create", "--assignee-object-id", identity["principalId"],
                   "--assignee-principal-type", "ServicePrincipal", "--role", role, "--scope", scope)  # fmt: skip
            return environment.result()["properties"]["defaultDomain"], identity

    def push(self, images: dict[str, str]) -> dict[str, str]:
        """Push the local images; each app gets its image by digest."""
        server = f"{self.registry}.azurecr.io"
        subprocess.run(["az", "acr", "login", "-n", self.registry, "--only-show-errors"], check=True)
        try:

            def one(item):
                agent, local = item
                ref = f"{server}/{self.app_name(agent)}"
                subprocess.run(["docker", "tag", local, ref], check=True)
                subprocess.run(["docker", "push", "-q", ref], check=True, stdout=subprocess.DEVNULL)
                subprocess.run(["docker", "rmi", ref], check=True, stdout=subprocess.DEVNULL)
                tags = az("acr", "repository", "show", "-n", self.registry, "--image", f"{self.app_name(agent)}:latest")
                return agent, f"{ref}@{tags['digest']}"

            with ThreadPoolExecutor() as pool:
                return dict(pool.map(one, images.items()))
        finally:
            subprocess.run(["docker", "logout", server], check=False, stdout=subprocess.DEVNULL)

    def arm(self, method: str, agent: str, body: dict | None = None):
        url = f"{ARM}{self.scope}/providers/Microsoft.App/containerApps/{self.app_name(agent)}?api-version={API}"
        return az("rest", "--method", method, "--url", url, *(["--body", json.dumps(body)] if body else []))

    def apply(self, images: dict[str, str], caller: str) -> str:
        """Create or update everything; return the orchestrator's URL."""
        domain, identity = self.base()
        print(f"{self.env}, {self.registry} and {self.identity} ready", flush=True)
        refs = self.push(images)
        leaves = [n for n in images if n != self.orchestrator]

        def deploy(agent: str) -> None:
            self.arm("put", agent, self.body(agent, refs[agent], domain, identity, leaves, caller))
            for _ in range(120):
                state = self.arm("get", agent)["properties"]["provisioningState"]
                if state == "Succeeded":
                    print(f"{agent:16} {self.url(agent, domain)}", flush=True)
                    return
                if state in ("Failed", "Canceled"):
                    raise SystemExit(f"{agent}: {state}; see `az containerapp revision list -g {self.group} -n {agent}`")
                time.sleep(5)
            raise SystemExit(f"{agent}: not ready after 10 minutes")

        with ThreadPoolExecutor() as pool:
            list(pool.map(deploy, images))
        return self.url(self.orchestrator, domain)

    def orchestrator_url(self) -> str:
        return "https://" + self.arm("get", self.orchestrator)["properties"]["configuration"]["ingress"]["fqdn"]

    def destroy(self) -> None:
        """Delete the agents' resource group and the identity's role on the Foundry account, which is kept."""
        identity = az("identity", "show", "-g", self.group, "-n", self.identity, check=False)
        if identity:
            az("role", "assignment", "delete", "--assignee", identity["principalId"], "--scope", self.model_scope())
        if az("group", "exists", "-n", self.group):
            az("group", "delete", "-n", self.group, "--yes")
        print(f"{self.group} deleted; {self.foundry['resource_group']} is kept")
