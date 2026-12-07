# Architecture

A map of UnderCover's executable components and how control passes between them.

- A labeled frame is a process. A box inside it is a unit of code that runs in that process.
- A solid arrow means "calls, and hands control to", labeled with how: a function call, HTTP, SQL or a model request.
- A dotted arrow is a return that decides what happens next.

Data files and documents aren't shown. This map is updated in the same commit as any change to which components run or how control passes between them. The e2e tests start their own copies of the backend (port 8001, database `e2e/undercover-e2e.db`) and the Vite dev server (port 5174); the map shows each component once.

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
    routes["API routes, one module per area<br/>backend/routes/<br/>app and request logging: backend/main.py"]
    claims["Claim reads and rules<br/>backend/claims.py"]
    runs["Runs and to-do lists<br/>backend/runs.py"]
    records["Policies, claim history, handlers<br/>backend/records.py"]
    documents["Wording and manual sections, instructions<br/>backend/documents.py"]
    sqlite[("SQLite, in-process<br/>backend/db.py")]
  end

  subgraph agentproc["Agent process: uv run -m agent"]
    cli["Command line, loads .env<br/>agent/__main__.py"]
    queuerunner["Queue runner<br/>run_queue(run_id, cap), agent/queue.py"]
    queueloop["Queue agent loop<br/>create_agent, missed-claims check"]
    queuetools["Queue tools<br/>list_waiting_claims, write_todos, work_claim"]
    runner["Claim runner, agent/main.py<br/>work_one(claim_id) calls run(claim_id, thread_id)"]
    loop["Claim agent loop<br/>create_agent, tool retries, call limit"]
    tools["Claim tools<br/>thin HTTP wrappers, tied to the claim"]
  end

  openrouter[["OpenRouter model"]]
  reset[["Reset: uv run -m backend.reset"]]
  e2e[["Playwright e2e tests"]]

  handler -->|clicks| dashboard
  dashboard -->|"fetch /api: reads, polling, get_current_run, sign_off, confirm_payment"| proxy
  proxy -->|HTTP| routes
  routes -->|function call| claims
  routes -->|function call| runs
  routes -->|function call| records
  routes -->|function call| documents
  claims -->|SQL| sqlite
  runs -->|SQL| sqlite
  records -->|SQL| sqlite

  cli -->|"HTTP: list_claims, to set the cap"| routes
  cli -->|"function call: a capped run"| queuerunner
  cli -->|"function call: one named claim"| runner
  queuerunner -->|"HTTP: start_run, get_instructions, end_run"| routes
  queuerunner -->|"invoke"| queueloop
  queueloop -->|"model request"| openrouter
  openrouter -.->|"tool calls or summary"| queueloop
  queueloop -->|"tool call"| queuetools
  queuetools -->|"HTTP: list_claims, write_todos"| routes
  queuetools -->|"work_claim: function call, fresh context"| runner
  runner -.->|"one-line report"| queuetools
  runner -->|"HTTP: start, get_instructions, record_step, get_claim, release"| routes
  runner -->|"invoke and stream"| loop
  loop -->|"model request"| openrouter
  openrouter -.->|"tool calls or final reply"| loop
  loop -->|"tool call"| tools
  tools -->|HTTP| routes
  tools -.->|"result or refusal"| loop

  reset -->|"function call: delete and seed"| sqlite
  e2e -->|"browser actions"| dashboard
  e2e -->|"HTTP via the proxy, in the agent's place"| proxy
```

Inside the agent process, every HTTP call goes through `Api` in `agent/api.py`. It numbers each run's request IDs and reads the backend's URL from `UNDERCOVER_API_URL`. Both agents get their model from `agent/llm.py`, and their reports, notes and failure text from `agent/report.py`. These are libraries the boxes call, not components that take control, so the map doesn't draw them. In the same way, every fetch the dashboard makes goes through `dashboard/src/api.ts`, whose types come from `dashboard/src/schema.ts`, generated from the API's schema.

## What's built

| Component | Code | Built in |
|---|---|---|
| API app: request logging, error responses, the health check | `backend/main.py` | Phase 1; Cleanup Phase 2 puts the request ID on every log line |
| API routes: the read operations | `backend/routes/` | Phase 1; Cleanup Phase 2 moves them from `backend/main.py`, one module per area |
| API routes: the write operations | `backend/routes/` | Phase 2; Cleanup Phase 2 moves them from `backend/main.py` |
| Policies, claim history and handlers | `backend/records.py` | Cleanup Phase 2, from the routes |
| Claim reads | `backend/claims.py` | Phase 1 |
| Claim rules: states, decisions, payments, sign-off, payment confirmation | `backend/claims.py` | Phase 2 |
| Claim rules: failed runs, left for a handler | `backend/claims.py` | Harness Phase 1 |
| Runs and to-do lists | `backend/runs.py` | Harness Phase 1 |
| Wording and manual sections: list, read, search | `backend/documents.py` | Harness Phase 1; Cleanup Phase 2 adds the instruction files |
| SQLite: tables, seed, connections | `backend/db.py` | Phase 1 |
| Reset | `backend/reset.py` | Phase 1 |
| OpenAPI schema writer, `uv run -m backend.openapi`: imports the app and writes `backend/openapi.json`, calling nothing else | `backend/openapi.py` | Cleanup Phase 3 |
| Dashboard's API types, `npm run api:types`: the schema writer, then `openapi-typescript` turns `backend/openapi.json` into `dashboard/src/schema.ts` | `package.json` | Cleanup Phase 5 |
| Vite `/api` proxy | `dashboard/vite.config.ts` | the skeleton |
| Vite `/api` proxy's target from `UNDERCOVER_API_URL` | `dashboard/vite.config.ts` | Phase 4 |
| Command line | `agent/__main__.py` | Phase 3; Phase 6 goes on past a failed claim; Harness Phase 3 runs the queue agent, with `--cap`; Cleanup Phase 4 loads `.env` here, not on import |
| Queue runner, queue agent loop, queue tools and the missed-claims check | `agent/queue.py` | Harness Phase 3; Cleanup Phase 4 works each claim through `work_one()` |
| Runner, agent loop and tools | `agent/main.py` | Phase 3; Phase 5 adds the closing note; Phase 6 adds model retries; Harness Phase 2 adds the document tools, tool retries and the call limit; Cleanup Phase 4 adds `work_one()`, and the runner logs a failed run itself |
| Backend client, the agent's copies of the backend's names, the claims it reads | `agent/api.py` | Cleanup Phase 4, from `agent/main.py`, with the URL from `UNDERCOVER_API_URL` |
| Model | `agent/llm.py` | Cleanup Phase 4, from `agent/main.py` |
| Reports, notes and failure text | `agent/report.py` | Cleanup Phase 4, from `agent/main.py` |
| Dashboard: queue and claim pages, for desktop, tablet and phone | `dashboard/src/` | Phase 4 |
| Dashboard: steps, sign-off, payment confirmation, instructions | `dashboard/src/` | Phase 5; Harness Phase 3 shows both sets of instructions |
| Dashboard: the current run's panel, the sections read, failed runs | `dashboard/src/` | Harness Phase 4; Cleanup Phase 5 moves the decision and failed runs panels out of `ClaimPage.tsx`, and every page's panels share `Panel.tsx` |
| Dashboard: the queue's filters and pages, read from and written to the address, from the claims the queue already fetches | `dashboard/src/Queue.tsx`, `dashboard/src/queueView.ts` | Cleanup Phase 6 |
| Dashboard's API client, its types taken from the generated `schema.ts` | `dashboard/src/api.ts` | Phase 4; Cleanup Phase 5 generates the types |
| Playwright e2e tests on their own servers | `e2e/`, `playwright.config.ts` | Phases 4 and 5 |
