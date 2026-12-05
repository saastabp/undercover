# Architecture

A map of UnderCover's executable components and how control passes between them.

- A labeled frame is a process. A box inside it is a unit of code that runs in that process.
- A solid arrow means "calls, and hands control to", labeled with how: a function call, HTTP, SQL or a model request.
- A dotted arrow is a return that decides what happens next.
- A dashed box is planned but not built yet.

Data files and documents aren't shown. This map is updated in the same commit as any change to which components run or how control passes between them.

```mermaid
flowchart TB
  handler(["Claims handler"])

  subgraph browser["Browser"]
    dashboard["Dashboard<br/>React app"]
  end

  subgraph vite["Vite dev server"]
    proxy["/api proxy"]
  end

  subgraph backend["Backend process: uvicorn"]
    routes["API routes<br/>backend/main.py"]
    claims["Claim reads and rules<br/>backend/claims.py"]
    sqlite[("SQLite, in-process<br/>backend/db.py")]
  end

  subgraph agentproc["Agent process: uv run -m agent"]
    cli["Command line<br/>agent/__main__.py"]
    runner["Runner<br/>run(claim_id, thread_id)"]
    loop["Agent loop<br/>LangChain create_agent"]
    tools["Tools<br/>thin HTTP wrappers"]
  end

  openrouter[["OpenRouter model"]]
  reset[["Reset: uv run -m backend.reset"]]
  e2e[["Playwright e2e tests"]]

  handler -->|clicks| dashboard
  dashboard -->|"fetch /api, polling"| proxy
  proxy -->|HTTP| routes
  routes -->|function call| claims
  routes -->|SQL| sqlite
  claims -->|SQL| sqlite

  cli -->|"HTTP: list_claims"| routes
  cli -->|"function call, one claim at a time"| runner
  runner -->|"HTTP: start, get_instructions, record_step, get_claim, release"| routes
  runner -->|"invoke and stream"| loop
  loop -->|"model request"| openrouter
  openrouter -.->|"tool calls or final reply"| loop
  loop -->|"tool call"| tools
  tools -->|HTTP| routes
  tools -.->|"result or refusal"| loop

  reset -->|"function call: delete and seed"| sqlite
  e2e -->|"browser actions"| dashboard
  e2e -->|"HTTP, in the agent's place"| routes

  classDef planned stroke-dasharray: 6 4
  class dashboard,e2e planned
```

## What's built

| Component | Code | Built in |
|---|---|---|
| API routes: the read operations, request logging | `backend/main.py` | Phase 1 |
| API routes: the write operations | `backend/main.py` | Phase 2 |
| Claim reads | `backend/claims.py` | Phase 1 |
| Claim rules: states, decisions, payments, sign-off, payment confirmation | `backend/claims.py` | Phase 2 |
| SQLite: tables, seed, connections | `backend/db.py` | Phase 1 |
| Reset | `backend/reset.py` | Phase 1 |
| Vite `/api` proxy | `dashboard/vite.config.ts` | the skeleton |
| Command line | `agent/__main__.py` | Phase 3 |
| Runner, agent loop and tools | `agent/main.py` | Phase 3 |
| Dashboard: queue and claim pages | `dashboard/src/` | planned, Phase 4 |
| Dashboard: steps, sign-off, payment confirmation, instructions | `dashboard/src/` | planned, Phase 5 |
| Playwright e2e tests on their own servers | `e2e/` | planned, Phases 4 and 5 |
