# maf-multi-agent-loop-specs-azure

The course creator from [multi-agent-loop-agents-cli](https://github.com/xbill9/multi-agent-loop-agents-cli) (researcher, judge, content builder, orchestrator over A2A), built on [Microsoft Agent Framework](https://github.com/microsoft/agent-framework) and Microsoft Foundry on Azure from the same YAML files. The runtime comes from [maf-multi-agent-loop-specs](https://github.com/xbill9/maf-multi-agent-loop-specs), which has the measured results. This repo has its own resource names and ports, so both can run side by side.

🟢 **Status, 2026-12-27:** deployed to Azure Container Apps with its own Foundry project, tested and torn down.

| Four topics, five runs each | Local containers | Azure Container Apps |
| --- | --- | --- |
| courses written | 20 of 20 | 20 of 20 |
| judge passed | 10 of 20 | 13 of 20 |
| median, one-round runs | 14.1 s | 14.3 s |
| median, three-round runs | 46.8 s | 42.5 s |

Evals, five trials per case on the local containers: researcher 20 of 20, judge 50 of 50, content builder 20 of 20. One run with every app scaled to zero took 123.5 s. `python3 article/summary.py 20261227T012809Z-azure-loops 20261227T012830Z-local-loops 20261227T012830Z-local` prints the figures from `results/`, and the write-up is in `article/`.

```
specs/                 copied unchanged from multi-agent-loop-agents-cli (make sync; commit in specs.lock.json)
maf.yaml               what differs here: the model and search tool, the Foundry project, the deployment, the local ports
loopgen/template/      the shared runtime: A2A server, Foundry model, the pipeline as a workflow
        │  make generate
        ▼
build/<agent>/         four small projects: app/agent.py from the spec, the runtime, a Dockerfile
```

| In the specs | Here |
| --- | --- |
| `gemini-3-flash-preview` | `gpt-5.4-mini` on Microsoft Foundry |
| `google_search` | `web_search`, Foundry's built-in web search |
| deployment | Azure Container Apps |

A model or tool with no entry in `maf.yaml` is an error, and so is a spec key the generator does not know.

## What a spec turns into

| Spec | This build |
| --- | --- |
| `instruction`, `description`, `model` | `agent_framework.Agent(...)`, `FoundryChatClient` |
| `tools: [google_search]` | `FoundryChatClient.get_web_search_tool()`, with `tool_choice` `required` |
| `output_schema` | the same Pydantic model as `response_format`, sent as a JSON schema |
| `pipeline` steps | edges of one `WorkflowBuilder` workflow |
| `loop`, `max_iterations`, `exit_when` | a conditional edge back to the first agent of the loop |
| each leaf over A2A | `A2AAgent`, same card path (`/a2a/app/.well-known/agent-card.json`) |
| `evals` | `loopgen eval`: the same cases and code metrics |

`Pipeline.next_agent` in `loopgen/template/pipeline.py` decides who goes next from the turns so far. The message on the workflow's edges carries the request, the order of turns and each agent's latest reply. When `max_iterations` is used up without a pass, the content builder still runs, and the final `/run` line says so.

## Run it

You need Docker or `python3`, and the Azure CLI signed in (`az login`) with the right to create a Foundry resource and assign a role on it.

```bash
make foundry        # the Foundry project and the gpt-5.4-mini deployment in maf.yaml, pay per token
make up-docker      # the four agents on 127.0.0.1:8501-8504
make ask            # "Create a course about the history of coffee."
make eval TRIALS=5  # the specs' eval cases, five times each
```

`make up-docker` gives the containers one Entra token from `az login`, so restart it when the token expires. `make up` runs the agents with `python3`, which renews its own; `make install` puts the packages there. Set `FOUNDRY_PROJECT_ENDPOINT` to use another project. `az group delete -n maf-spec-azure-rg` removes what `make foundry` makes; Azure keeps the deleted account recoverable until `az cognitiveservices account purge`.

### On Azure Container Apps

```bash
make apply                # registry, environment, identity and four apps in maf-spec-azure-apps-rg
make ask TARGET=azure
make measure TARGET=azure RUNS=5
make destroy              # deletes maf-spec-azure-apps-rg; the Foundry project stays
```

The leaves have internal ingress, so only apps in the same environment reach them. The orchestrator's one access control is an IP rule for the machine that ran `make apply` (`--allow-ip` for another address). The apps share a managed identity that can pull the images and call the model. The environment stores no logs.

## Tests

`make check` needs no credentials. It renders every spec, runs each generated leaf through the Foundry client with the HTTP call faked, runs the generated pipeline over real A2A servers on 127.0.0.1 with a scripted model, and checks each app's ingress settings. `make test-image` runs the leaf and pipeline tests inside the image on its pinned packages.

To change an agent, edit its YAML in multi-agent-loop-agents-cli and push, then `make sync generate` here.

Agent instructions follow GoogleCloudPlatform/devrel-demos (Apache 2.0) by way of multi-agent-loop.
