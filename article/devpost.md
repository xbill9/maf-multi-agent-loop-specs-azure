## Inspiration

A four-agent course creator already ran on Google's ADK, described in 158 lines of YAML. This project runs the same YAML on Microsoft Agent Framework and Azure.

## What it does

Give it a topic and it writes a course. A researcher searches the web and a judge checks the findings. The two take turns until the judge passes the research, for up to three rounds. A content builder then writes the course, and an orchestrator runs the loop.

## How we built it

- A small Python generator turns the YAML specs into four Agent Framework projects
- `maf.yaml`, 34 lines, maps the model to `gpt-5.4-mini` on Microsoft Foundry and the search tool to Foundry's web search
- The loop is an Agent Framework workflow with conditional edges
- The orchestrator calls the other three agents over A2A
- One command deploys all four to Azure Container Apps

## Challenges we ran into

- When a remote agent fails, `A2AAgent` returns the failure as ordinary reply text, so the pipeline reads the A2A task state and stops the run
- With every app scaled to zero, one run took 123.5 s, against a median of 14.3 s for one-round runs on warm apps

## Accomplishments that we're proud of

- 158 lines of specs run unchanged on a second framework and cloud
- 20 of 20 runs on Azure wrote a course
- 90 of 90 eval trials passed on the local agents

## What we learned

The number of rounds sets the time: a median of 14.3 s for one round and 42.5 s for three. The judge never passed the research in 7 of 20 Azure runs, and the course was still written, so a caller should read the loop's exit flag first. The facts in the generated courses were not checked.

## What's next

Authentication on the orchestrator, which has an IP rule as its only access control.

Full write-up: https://dev.to/xbill/building-cross-platform-agents-from-yaml-a-four-agent-microsoft-agent-framework-loop-on-azure-5f18
