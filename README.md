# strands-multi-agent-loop-specs-azure

The course creator from [multi-agent-loop-agents-cli](https://github.com/xbill9/multi-agent-loop-agents-cli) (researcher, judge, content builder, orchestrator over A2A), built on [Strands Agents](https://github.com/strands-agents/sdk-python) and Microsoft Foundry on Azure from the same YAML files. It is the Azure sibling of [strands-multi-agent-loop-specs](https://github.com/xbill9/strands-multi-agent-loop-specs), which runs on Amazon Bedrock.

⚠️ **Status, 2026-12-25: scaffold.** The offline checks pass. It has not run against a live Foundry model or on Azure Container Apps, and the images have not been built.

```
specs/                 copied unchanged from multi-agent-loop-agents-cli (make sync; commit in specs.lock.json)
strands.yaml           what differs here: the model and search tool, the Foundry project, the deployment, the local ports
loopgen/template/      the shared runtime: A2A server, Foundry model, the pipeline as a Strands Graph
        │  make generate
        ▼
build/<agent>/         four small projects: app/agent.py from the spec, the runtime, a Dockerfile
```

| In the specs | Here | In the AWS sibling |
| --- | --- | --- |
| `gemini-3-flash-preview` | `gpt-5.4-mini` on Microsoft Foundry | Amazon Nova 2 Lite on Bedrock |
| `google_search` | `web_search`, Foundry's built-in web search | `nova_grounding` |
| deployment | Azure Container Apps | Bedrock AgentCore Runtime |

A model or tool with no entry in `strands.yaml` is an error, and so is a spec key the generator does not know.

## What differs from the AWS sibling

- `leaf.py` uses Strands' `OpenAIResponsesModel` against the Foundry project's `/openai/v1` endpoint, with an Entra token in place of an API key.
- Web search is required (`tool_choice: required`) on the agent that has it. The cited pages are listed at the end of its reply, under `Sources:`.
- Strands does not report the calls of a built-in tool, so `SearchLog` reads the search queries from the streamed reply. The `searched` eval needs them.
- `pipeline.py` is the same Strands Graph without the AWS request signing. Between the apps, access is controlled by the network.
- `azure.py` comes from [maf-multi-agent-loop-specs](https://github.com/xbill9/maf-multi-agent-loop-specs), the Microsoft Agent Framework build, with its own resource names.

## Run it

You need Docker or `python3`, and the Azure CLI signed in (`az login`) with the right to create a Foundry resource and assign a role on it.

```bash
make foundry        # the Foundry project and the gpt-5.4-mini deployment in strands.yaml, pay per token
make up-docker      # the four agents on 127.0.0.1:8501-8504
make ask            # "Create a course about the history of coffee."
make eval TRIALS=5  # the specs' eval cases, five times each
```

`make up-docker` gives the containers one Entra token from `az login`, so restart it when the token expires. `make up` runs the agents with `python3`, which renews its own; `make install` puts the packages there. Set `FOUNDRY_PROJECT_ENDPOINT` to use another project. `az group delete -n strands-spec-rg` removes what `make foundry` makes.

### On Azure Container Apps

```bash
make apply                # registry, environment, identity and four apps in strands-spec-apps-rg
make ask TARGET=azure
make measure TARGET=azure RUNS=5
make destroy              # deletes strands-spec-apps-rg; the Foundry project stays
```

The leaves have internal ingress, so only apps in the same environment reach them. The orchestrator's one access control is an IP rule for the machine that ran `make apply` (`--allow-ip` for another address). The apps share a managed identity that can pull the images and call the model. The environment stores no logs.

## Tests

`make check` needs no credentials. It renders every spec, runs the generated researcher and judge through Strands' Responses model against a fake Foundry endpoint on 127.0.0.1, runs the generated pipeline over real A2A servers with a scripted model, and checks each app's ingress settings. It needs `strands-agents` 1.71 or later: earlier versions fail on a web citation with `openai` 3. `make test-image` runs the leaf and pipeline tests inside the image on its pinned packages.

To change an agent, edit its YAML in multi-agent-loop-agents-cli and push, then `make sync generate` here.

Agent instructions follow GoogleCloudPlatform/devrel-demos (Apache 2.0) by way of multi-agent-loop.
