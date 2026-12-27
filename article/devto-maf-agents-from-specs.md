---
title: "Building Cross-Platform Agents From YAML: A Four-Agent Microsoft Agent Framework Loop on Azure Container Apps"
published: false
description: "The YAML specs behind a four-agent ADK loop generate a Microsoft Agent Framework build for Azure Container Apps. A 34-line file maps the model and the search tool to Microsoft Foundry, and the specs stay unchanged."
tags: azure, agents, a2a, python
cover_image: https://raw.githubusercontent.com/xbill9/maf-multi-agent-loop-specs-azure/main/article/devto-cover.5f8ecc96.jpg
---

This article provides a step by step guide to generating a Microsoft Agent Framework multi-agent loop from YAML specs and deploying it to Azure Container Apps. The specs were written for Google's ADK: a researcher, a judge, a content builder and an orchestrator. A small generator turns the same files into four Agent Framework projects that run on `gpt-5.4-mini` in Microsoft Foundry.

https://github.com/xbill9/maf-multi-agent-loop-specs-azure

**158 lines of specs carry over unchanged, and a 34-line file maps them to Azure.** On Azure Container Apps, 20 of 20 runs wrote a course, and the judge passed the research in 13 of them. The other 7 used all three rounds without a pass. The number of rounds sets the time: a median of 14.3 s for one round and 42.5 s for three.

---

#### What Is Being Generated?

The specs come from [multi-agent-loop-agents-cli](https://github.com/xbill9/multi-agent-loop-agents-cli), which turns them into ADK projects on Cloud Run. That build is covered in [Agents From Specs](https://dev.to/gde/agents-from-specs-generating-a-four-agent-adk-loop-with-agents-cli-20-plan-and-apply-included-1l9e), and the AWS build in [A Four-Agent Strands Loop on Bedrock AgentCore](https://dev.to/aws-builders/building-cross-platform-agents-from-yaml-a-four-agent-strands-loop-on-bedrock-agentcore-3b06). The researcher and the judge take turns until the judge returns `pass`, for up to three rounds. The content builder then writes the course.

| In the spec | ADK build | Agent Framework build |
| :--- | :--- | :--- |
| `instruction`, `model` | `Agent`, `Gemini` | `Agent`, `FoundryChatClient` |
| `tools: [google_search]` | `google_search` | Foundry's web search tool |
| `output_schema` | `output_schema=` | `response_format` with a Pydantic model |
| `loop`, `exit_when` | `LoopAgent` | conditional edges in a workflow |
| Agent to agent calls | A2A | A2A, on the environment's internal network |

---

#### At This Point You Should Have…

- An Azure subscription where you can create a Foundry resource and assign a role on it
- The Azure CLI, signed in with `az login`
- Docker, `python3`, `git` and `make`

```bash
git clone https://github.com/xbill9/maf-multi-agent-loop-specs-azure
cd maf-multi-agent-loop-specs-azure
make install
make check
```

`make check` needs no credentials. It runs the linter and 20 offline tests, and confirms that the generated code matches the specs.

---

#### Step 1 — Map the Specs to Azure

The specs name Google's model and search tool. `maf.yaml` holds everything that differs on Azure. The top of the file maps the names, and the next block describes the model deployment:

```yaml
models:
  gemini-3-flash-preview: gpt-5.4-mini
tools:
  google_search: web_search  # Foundry's built-in web search

foundry:
  resource_group: maf-spec-azure-rg
  location: eastus2
  project: maf-spec-azure
  deployments:
    gpt-5.4-mini: {version: "2026-03-17", sku: GlobalStandard, capacity: 500}  # 500,000 tokens a minute
```

A model or tool with no entry in this file stops the generator with an error. So does a spec key it does not know, which means a new field in the specs cannot be dropped without notice.

---

#### Step 2 — Generate the Projects

```bash
make generate
```

```plaintext
generated researcher, judge, content-builder, orchestrator in build/
```

The judge's spec has a prompt and an output schema. They become a Pydantic model and an agent in `build/judge/app/agent.py`, shown here with the prompt and field descriptions left out:

```python
class JudgeFeedback(BaseModel):
    """Structured feedback from the Judge agent."""

    status: Literal["pass", "fail"]
    feedback: str


agent = Agent(
    foundry(MODEL),
    instructions=INSTRUCTION,
    name="judge",
    description="Evaluates research findings for completeness and accuracy.",
    default_options={"response_format": JudgeFeedback},
)
```

The orchestrator's block becomes a declaration of the loop:

```python
research_loop = Loop(
    name="research_loop",
    agents=(
        "researcher",
        "judge",
    ),
    max_iterations=3,
    exit_when=ExitWhen(state="judge_feedback", field="status", equals="pass"),
)
```

---

#### Step 3 — Run the Loop as a Workflow

An Agent Framework workflow has executors and edges, and an edge can carry a condition. The runtime adds an edge for every hand-over the spec allows, including the one from the judge back to the researcher. Each edge opens only when its target runs next:

```python
b = WorkflowBuilder(name=self.name, start_executor=turns[self.entry], max_iterations=self.max_turns + 1)
for a, z in self.edges():
    b.add_edge(turns[a], turns[z], condition=opens(z))
return b.build()
```

One function, `next_agent`, decides who runs next from the turns so far. It reads the judge's `status` field in Python with no model call. The message on the edges carries the request, the order of turns and each agent's latest reply.

---

#### Step 4 — Plan an Edit

Change `max_iterations: 3` to `4` in the specs and ask for the diff:

```bash
make diff
```

```plaintext
  ~orchestrator/app/agent.py
--- build/orchestrator/app/agent.py
+++ specs/orchestrator/app/agent.py
@@ -7,7 +7,7 @@
 research_loop = Loop(
     name="research_loop",
     agents=("researcher", "judge",),
-    max_iterations=3,
+    max_iterations=4,
     exit_when=ExitWhen(state="judge_feedback", field="status", equals="pass"),
 )
 
1 file(s) in build/ would change
```

`build/` is committed, so a spec edit and the code it generates can be reviewed together.

---

#### Step 5 — Create the Foundry Project

```bash
make foundry
```

```plaintext
gpt-5.4-mini 2026-03-17 on maf-spec-azure-foundry-SUBID
endpoint https://maf-spec-azure-foundry-SUBID.services.ai.azure.com/api/projects/maf-spec-azure

real	7m7.471s
```

This creates a Foundry account, a project and one pay-per-token model deployment, and gives the signed-in user the `Foundry User` role. The agents use Entra identities, so there is no API key to store.

---

#### Step 6 — Apply to Azure Container Apps

```bash
make apply
```

```plaintext
maf-spec-azure-env, mafspecazureSUBID and maf-spec-azure-agents ready
Login Succeeded
judge            https://judge.internal.ENV_ID.eastus2.azurecontainerapps.io
orchestrator     https://orchestrator.ENV_ID.eastus2.azurecontainerapps.io
content_builder  https://content-builder.internal.ENV_ID.eastus2.azurecontainerapps.io
researcher       https://researcher.internal.ENV_ID.eastus2.azurecontainerapps.io

real	2m57.783s
```

One command builds and pushes four images and creates a registry, an environment, a managed identity and four apps with 0.5 vCPU and 1 GiB each. The identity may pull the images and call the model.

---

#### Step 7 — Ask for a Course

```bash
make ask TARGET=azure
```

```plaintext
[researcher round 1, 14.79 s] Absolutely — here’s a ready-to-use **course on the history of coffee**. It’s designed as a flexible humanities / world history course that c
[judge round 1, 5.27 s] {"status":"pass","feedback":"The research findings are sufficient to create a high-quality course. They include a clear course structure, le
[content_builder round 1, 9.49 s] # Coffee: A Global History from Ethiopia to the Modern Cup  ## Course Description  Coffee is more than a beverage. It is a crop, a commodity

29.58 s, loops {'research_loop': {'rounds': 1, 'exited': True}}, last reply from content_builder: 8172 chars
```

---

#### Step 8 — Check the Access

The three workers have internal ingress, so only apps in the same environment reach them. The orchestrator is public with one IP rule, set to the address of the machine that ran `make apply`. The last line changes that rule to another address and calls again:

```plaintext
orchestrator /health, this machine's address allowed: 200
researcher agent card from outside: 404
judge agent card from outside: 404
content-builder agent card from outside: 404
orchestrator /health, only 192.0.2.1 allowed: 403
```

The IP rule is the orchestrator's only access control. Add authentication before opening it to anyone else.

---

#### Step 9 — Watch the Judge Say No

"Create a course about the Agent2Agent protocol's agent card fields" is the hardest of the four test topics. One run on Azure:

```plaintext
[researcher round 1, 7.9 s] Here’s a course outline you can use to teach the **Agent2Agent (A2A) protocol’s agent card fields**. The official A2A/Agent Mesh docs show t
[judge round 1, 2.04 s] {"status":"fail","feedback":"The outline is a solid start, but it is not yet sufficient for a high-quality course on the A2A agent card fiel
[researcher round 2, 13.82 s] Here’s a **revised course** grounded in the official A2A agent card schema and the SDK/spec artifacts, with the earlier generic assumptions 
[judge round 2, 2.25 s] {"status":"fail","feedback":"The findings are still not sufficient for a high-quality course. You have a plausible field list, but the resea
[researcher round 3, 3.8 s] I can help with that, but I need to be careful: the current findings are **not yet strong enough to build a fully authoritative course** abo
[judge round 3, 1.78 s] {"status":"fail","feedback":"The findings are still not sufficient for a high-quality course. You have a plausible field list, but the resea
[content_builder round 1, 7.62 s] # Course: Understanding Agent2Agent (A2A) Agent Card Fields  ## Course Overview  The A2A Agent Card is the discovery document an agent expos

39.25 s, loops {'research_loop': {'rounds': 3, 'exited': False}}, last reply from content_builder: 7472 chars
```

The judge asked for exact data types and required fields from the official schema. In round three the researcher replied that it had not verified them. The course was still written, and its overview says the findings "do **not yet fully verify the canonical A2A schema**".

---

#### 🔎 Tip: Read the Loop's Exit Flag

When the rounds run out, the loop hands over to the content builder, as ADK's `LoopAgent` does. The last line of the reply records it:

```plaintext
"loops": {"research_loop": {"rounds": 3, "exited": false}}
```

A caller that publishes the course should check `exited` first.

---

#### 🔎 Tip: Read the A2A Task State

When a remote agent fails, `A2AAgent` returns the failure as ordinary reply text. A pipeline that reads only the text would pass the error on to the judge as research. `RemoteAgent` in `pipeline.py` reads the state of the A2A task and stops the run if it is failed, rejected or canceled. An offline test covers an agent that crashes.

---

#### 🔎 Tip: Plan for the Cold Start

With `min_replicas: 0`, every app stops when it is idle, and each agent starts when it is first called. One coffee run with all four apps at zero took 123.5 s at the client, against a median of 14.3 s for one-round runs on warm apps. The orchestrator's own clock starts once it is up:

```plaintext
100.62 s, loops {'research_loop': {'rounds': 1, 'exited': True}}, last reply from content_builder: 8209 chars
```

Setting `min_replicas: 1` in `maf.yaml` keeps the apps running, and is billed. That setting was not tested here.

---

#### Compare and Contrast

The same four topics, five runs each, four at a time, with the same images in both columns:

| | Agents on this machine | Agents on Container Apps |
| :--- | ---: | ---: |
| Courses written | 20 of 20 | 20 of 20 |
| Judge passed | 10 of 20 | 13 of 20 |
| Passed in round one | 9 of 20 | 8 of 20 |
| Median, one-round runs | 14.1 s | 14.3 s |
| Median, three-round runs | 46.8 s | 42.5 s |
| Researcher, median call | 8.8 s | 8.3 s |
| Judge, median call | 2.3 s | 1.9 s |
| Content builder, median call | 6.7 s | 6.8 s |

At the same number of rounds, the two columns are close. The topic makes the difference:

| Topic | Local: judge passed | Azure: judge passed |
| :--- | ---: | ---: |
| History of coffee | 5 of 5 | 5 of 5 |
| Curling | 2 of 5 | 4 of 5 |
| Tokyo population in 2020 | 3 of 5 | 3 of 5 |
| A2A agent card fields | 0 of 5 | 1 of 5 |

The specs carry their own eval cases. They ran against the local agents, five trials per case:

| Agent | Check | Passed |
| :--- | :--- | ---: |
| Researcher | Searched the web | 20 of 20 |
| Judge | Verdict equals the label | 50 of 50 |
| Content builder | Course structure | 20 of 20 |

---

#### Step 10 — Tear It Down

```bash
make destroy
az group delete -n maf-spec-azure-rg --yes
az cognitiveservices account purge -l eastus2 -g maf-spec-azure-rg -n maf-spec-azure-foundry-SUBID
```

`make destroy` deletes the apps, the registry, the environment and the identity. It took 25 minutes 18 seconds, spent waiting for Azure to delete the resource group. The second command deletes the Foundry project and took 63 seconds. Azure keeps a deleted Foundry account in a recoverable state, and the last command removes it for good.

---

#### So, Which One?

Shared specs fit a team that runs the same agents on more than one cloud, or wants to compare frameworks with the prompts held constant. A prompt edit happens once and each build picks it up. Container Apps fits when the agents already ship as containers and should cost no compute while idle. For one Agent Framework loop on one cloud, writing the agents by hand is less to maintain.

---

#### Summary

The goal of this article was to run a four-agent loop on Azure Container Apps from specs written for another framework. The key to the solution was a small mapping file for the model and the search tool, with an Agent Framework workflow standing in for ADK's loop. The results were:

- 🟢 158 lines of specs unchanged, plus 34 lines of mapping, generate four Agent Framework projects
- 🟢 Foundry project in 7 minutes 7 seconds, four container apps in 2 minutes 58 seconds
- 🟢 20 of 20 runs on Azure wrote a course
- 🟢 The workers answer 404 from outside, and the orchestrator answers 403 to an address off its list
- 🟢 Evals: 90 of 90 trials passed
- ⚠️ Three rounds take about three times as long as one: 42.5 s against 14.3 s
- ⚠️ A run with every app at zero took 123.5 s, so plan for the cold start
- ⚠️ `make destroy` took 25 minutes 18 seconds
- ❌ The judge never passed the research in 7 of 20 runs on Azure and 10 of 20 locally
- ❌ When every round fails, the course is still written, so read the exit flag

Scope: one region (eastus2), one model (`gpt-5.4-mini`, version 2026-03-17), 20 runs per column on 2026-12-27 UTC. Both columns ran at the same time against two separate Foundry deployments of the same model, version and capacity. The agents ran Agent Framework 1.29.0 with a2a-sdk 1.4.1 on Python 3.14.11. The evals ran on the local agents only. The facts in the generated courses were not checked.

The strategy for generating a Microsoft Agent Framework loop from shared specs and deploying it to Azure Container Apps was validated with an incremental step by step approach.

---

#### References

- [maf-multi-agent-loop-specs-azure on GitHub](https://github.com/xbill9/maf-multi-agent-loop-specs-azure)
- [multi-agent-loop-agents-cli: the specs and the ADK build](https://github.com/xbill9/multi-agent-loop-agents-cli)
- [Microsoft Agent Framework on GitHub](https://github.com/microsoft/agent-framework)
- [Ingress in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/ingress-overview)
