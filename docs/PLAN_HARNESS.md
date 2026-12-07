# Plan: the harness

This plan builds the brief in `docs/HARNESS.md`. Today our code organizes the agent's work: the command line feeds it one claim at a time, and each claim's run gets the whole policy wording. After this build, the agent organizes the work itself. A **queue agent** plans the run as a to-do list the team can watch, hands each claim to a fresh **claim agent**, and ends with a summary for the handlers. The claim agent looks up the sections of the wording and the claims manual it needs, as a handler would. The harness around both agents puts problems right automatically: retries, limits, a second try for a failed claim, and a check for missed claims before the run ends.

There are five phases, each building on the last. Each phase ends with its tests, a passing pre-commit hook, its criteria ticked here, an update to `docs/STATUS.md`, an update to `docs/ARCHITECTURE.md` wherever the phase changes how the components connect, and a commit. `docs/PLAN.md` is the pilot's finished plan and stays as it is.

## Design decisions

These choices shape the build and are worth reviewing before it starts.

### The model organizes the work; the code guarantees the rules

The brief asks for two kinds of thing, and they belong in different places.

- **Judgment goes to the model:** the order to work the claims in, the to-do list, what to look up in the manual, the decision itself and the summary for the handlers.
- **Promises go in code:** the cap on a run, a failed claim never stopping the run, a second try then a handler, no claim decided or paid twice, and the check for missed claims. The brief states these as guarantees, and a model asked nicely is not a guarantee. This is the same reasoning as the pilot's $1,000 rule: the instructions describe the rule, but nothing depends on the model obeying them.

Every decision below follows from this split.

### Two agents: the queue agent and the claim agent

Both are LangChain's `create_agent` with middleware, on OpenRouter, as today. There is no new framework: the subagent is the pattern LangChain documents as an agent called through a tool.

- **The queue agent** runs once for the whole run. It has three tools:
  - `list_waiting_claims`: the waiting claims, with each claim's ID, date submitted, type and amount claimed
  - `write_todos`: replaces the run's to-do list
  - `work_claim`: hands one claim to a claim agent and returns its one-line report

  Its final reply is the summary for the handlers.
- **The claim agent** is today's agent, given a fresh start for each claim by `work_claim`. It gets only its instructions and "Work claim CLM-1001". It reports back in one line:
  - the decision and payout, such as `CLM-1001  decided  approve $420.00  paid`
  - or what went wrong, such as `CLM-1007  failed: ReadTimeout. Back in the queue for one more try`

  The line is built by code from the claim's record, not written by the model, so it's always accurate. The queue agent's context grows by one short line per claim, not by the claim's whole conversation. That is how the brief's "stops each step getting more expensive as the run goes on" is met.
- **The runner keeps recording every step on the claim**, exactly as in the pilot, so the claim page still shows the claim agent's work step by step.
- **The claim agent's tools are tied to its claim.** `get_claim`, `record_decision` and `pay_claim` no longer take a claim ID: each acts on the claim the agent was given. The claim agent can't act on another claim, and has one fewer ID to get wrong. `get_policy` and `get_claim_history` keep their IDs, which come from the claim's record.
- **Claims are worked one at a time.** Working several at once is Week 2's swarm, so this build doesn't do it.

### The to-do list

- **The list is stored in the backend, not kept in the agent's memory.** That way the dashboard can show it. LangChain has a to-do middleware, but it keeps the list inside the agent's state, and its statuses are only `pending`, `in_progress` and `completed`. The brief needs a fourth, "left for a handler". So `write_todos` is a thin wrapper around a new API operation, like every other tool.
- **Each call replaces the whole list,** as LangChain's and Claude Code's to-do tools do. A list of items, each with `content` and a `status` of `to_do`, `in_progress`, `done` or `left_for_handler`, is easier for a model to get right than edits to single items.
- **A run is a record in the backend:** its ID, its cap, when it started and ended, its to-do list and its summary. The queue runner starts the run and ends it with the queue agent's final reply. If the run fails, it ends it with a summary that names the error, so a run never stays "running", unless the process itself is killed.
- **The queue page shows the current run,** meaning the latest one started: its to-do list with a status badge on each item, then the summary once the run has ended. It refreshes with the queue every 5 seconds.

### The cap

- `uv run -m agent --cap 5` starts a run capped at five claims. `uv run -m agent` caps the run at the number of claims waiting, so it works them all.
- **The cap counts distinct claims started.** A second try at a claim doesn't use up another place.
- **`work_claim` enforces the cap.** Once the run has started its cap of claims, it refuses any new claim with "this run's cap of 5 claims is reached". The queue agent is told the cap, but doesn't have to keep count.
- **`uv run -m agent CLM-1001` still works one named claim.** It runs the claim agent directly, as in the pilot, with no queue agent and no to-do list. The failure rules below still apply, because they live in the backend.

### Failures: a second try, then a handler

The brief: "A claim that fails before it is decided goes back in the queue to be tried again, and a claim that fails twice is left for a handler."

- **Failed runs are counted in the backend.** `release_claim` now takes the run's thread ID and a reason, and records the failure in a new `failed_runs` table. The pilot's release always put the claim back in the queue. Now a claim's first failed run puts it back in `waiting`, and its second moves it to a fifth state, `left_for_handler`. The backend counts all of a claim's failed runs, not only those in the current run. `uv run -m backend.reset` clears them.
- **A run "fails" when it ends without a decision, for whatever reason:** a model error, a timeout, a step that keeps failing, or a model that stops without deciding.
- **Left for a handler is a state, not a decision.** The pilot chose not to have the system invent a "refer" the agent never made. A claim that couldn't be worked has no decision, so it gets a state of its own. `start_claim` moves only `waiting` claims, so the agent can't pick it up again. The dashboard shows it in Raspberry, the brand's fifth color, as the alert it is.

```
waiting ◀──── release: first failed run ────┐
   │                                         │
   └──start──▶ in_progress ──────────────────┤
                  │                          └── release: second failed run ──▶ left_for_handler
                  ├──decision──────────────▶ decided ◀──sign-off──┐
                  └──approve over $1,000───▶ waiting_for_signoff ──┘
```

- **One bad claim never stops the run.** `work_claim` catches any failure of the claim's run and returns it as the claim's one-line report. The runner has already released the claim by then, in its `finally`, as in the pilot. The queue agent's instructions tell it to put a claim that's back in the queue at the end of its to-do list for one more try. If it doesn't, the check for missed claims below catches it.
- **Nothing is decided or paid twice.** The backend already guarantees this: a claim has at most one decision and one payment, `record_decision` needs a claim `in_progress`, and `pay_claim` refuses a second payment. Retries can't break it. A retried `pay_claim` whose first call went through gets "already paid" back, as a refusal the model can read.

**Problems are put right where they happen,** in middleware and settings on the claim agent:

| Problem | What puts it right |
|---|---|
| The model provider refuses or fails a call | The client retries up to 10 times with backoff, as in the pilot |
| A model call hangs | A 60-second timeout on each model call, then the retries above |
| A call to our backend fails (a network error or a 5xx) | LangChain's `ToolRetryMiddleware` retries it twice with backoff. If it still fails, the claim's run fails and the claim goes back in the queue |
| The claim agent goes round in circles | LangChain's `ModelCallLimitMiddleware` ends a claim's run after 30 model calls. A claim takes about 10. The run then ends without a decision and the claim goes back in the queue |

### The check for missed claims

The brief: "Before it finishes, the agent checks that it has not missed a waiting claim within its cap."

- **The instructions tell the queue agent to check:** call `list_waiting_claims` again before writing the summary.
- **A middleware makes sure the check happens.** On the queue agent, an `after_model` hook fires when the model replies without a tool call, which means it's about to finish. The hook asks the backend what is still waiting. It finds a missed claim if either:
  - a claim this run started is back in `waiting` and needs its second try, or
  - the run has places left under its cap and claims are still waiting.

  If it finds any, it sends the agent back to work with a message naming them. It does this at most three times, so a model that won't comply can't loop forever. The command line then reports whatever was missed.
- **This is a stop check, the same idea as a Claude Code Stop hook.** The harness checks the agent's own claim to be finished. It's tested with a stub model that tries to finish early.

### Looking things up in the wording and the manual

- **Three new read operations, each wrapped as a tool:**
  - `list_sections(document)`: the headings of the policy wording or the claims manual
  - `read_section(document, section)`: one section's text
  - `search_documents(query)`: the sections that mention a word or phrase, with the lines that do

  `search_documents` is how a handler finds the rule on monkeys inside the manual's "7. Interpretation notes". The headings alone don't show it. The documents are `policy_wording` and `claims_manual`, split on their `## ` headings. A section is named by its number, such as 9.
- **The claim agent loses `get_policy_wording`,** and the API loses `GET /api/policy-wording`, because nothing else uses it. The agent is no longer handed whole documents.
- **The claim page shows what the agent read.** The runner records each `read_section` result as a step of a new kind, `read`, with the section's name, such as `Claims manual 9. Repeat claims`, in place of the shortened text. The steps list shows these steps. The claim's decision panel also lists the sections read, so a handler checking the decision can see what it rests on.
- **A decision may rest on a section of the manual.** `policy_section` stays one section, which can now be a manual section, written as `Claims manual 9. Repeat claims`. A third claim in 12 months is referred under the manual, not the wording.
- **The backend never reads `data/evals/`,** as before. It now reads the manual as well as the wording.

### The model

- The default becomes `deepseek/deepseek-v4.1-flash` with low reasoning effort, as the brief asks. `MODEL_NAME` still overrides it, and then no reasoning effort is set, as today.
- For the default model, OpenRouter is asked for `require_parameters`, as in the Week 1 Day 4 trial that chose it. OpenRouter then picks only providers that support everything we send: the tools and the reasoning effort. That trial found a provider that ignored the reasoning setting. In our own MiMo run, a provider listed as supporting Structured Outputs ignored the schema. Without `require_parameters`, OpenRouter could route to a provider that drops part of the request.
- Both agents use the same model.

### The instructions

- **Two documents, in `backend/instructions/`:**
  - `queue.md`, for running the queue
  - `claim.md`, for working a claim, which replaces `backend/instructions.md`

  `GET /api/instructions` returns both, as `{"queue": …, "claim": …}`. The Instructions page shows both, read-only, under "Running the queue" and "Working a claim".
- **Written from the policy wording and the manual only.** I won't open `data/evals/`.
  - `claim.md` follows the manual's "4. Working a claim". It says where to look things up: the claim's benefit and the general exclusions in the wording; documents, the payout and repeat claims in the manual; and a search for anything unusual in the story. The rules on what to approve, decline and refer come from the manual's "2. The three decisions".
  - `queue.md` covers the to-do list, the order (oldest first, because those customers have waited longest), handing each claim to `work_claim`, one more try for a claim that failed, the check before finishing, and what the summary says.

### The dashboard

- **The queue page gets a "Current run" panel** between the counts and the claims: the run's ID, when it started, its cap, whether it's running or ended, its to-do list and, once ended, its summary. To-do statuses use the claim states' colors:
  - To do: Cerulean
  - In progress: Marigold
  - Done: Sea Green
  - Left for a handler: Raspberry
- **A fifth state, Left for a handler,** gets its own count, badge and queue card. Its claim page says the agent couldn't work it and lists its failed runs, each with its time and reason. There's no handler action for it yet; see the decisions below.
- **The claim page** labels `read` steps as "Read" and lists the sections read in the decision panel.
- **Every view works at 360, 768 and 1024px.** The e2e screen tests cover the new panel and state.

### Testing and conventions

- **Tests never call a model.** The pilot's scripted stub model drives both agents. Tests pass `run_queue` a stub for the queue agent and a function that gives each claim its own stub claim agent. A stub that raises stands in for a model provider that fails.
- **Each behavior the brief lists gets its own test:**
  - the to-do list stored and shown
  - the cap
  - a failed claim that doesn't stop the run
  - a failed claim going back in the queue and being tried again
  - a claim that fails twice left for a handler
  - the check for missed claims
- **Logging** follows the global standard:
  - The queue runner logs the run's start and end with its run ID, cap and `duration_ms`.
  - `work_claim` logs each claim with its thread ID, outcome and `duration_ms`.
  - The missed-claims check logs each reminder.
  - The backend logs each to-do write (run ID and number of items), each run's start and end, each failed run, and the move to `left_for_handler`, all with the request ID.
- **Docstrings** follow the pilot's rules: one-line docstrings on routes, NumPy style on other public functions and classes, and every `if` body on its own lines.

### The architecture map

`docs/ARCHITECTURE.md` gets the queue agent, its tools and the claim runner it calls, and the backend's new run and document modules. The planned map:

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
    runs["Runs and to-do lists<br/>backend/runs.py"]
    documents["Wording and manual sections<br/>backend/documents.py"]
    sqlite[("SQLite, in-process<br/>backend/db.py")]
  end

  subgraph agentproc["Agent process: uv run -m agent"]
    cli["Command line<br/>agent/__main__.py"]
    queuerunner["Queue runner<br/>run_queue(run_id, cap)"]
    queueloop["Queue agent loop<br/>create_agent, missed-claims check"]
    queuetools["Queue tools<br/>list_waiting_claims, write_todos, work_claim"]
    runner["Claim runner<br/>run(claim_id, thread_id)"]
    loop["Claim agent loop<br/>create_agent, tool retries, call limit"]
    tools["Claim tools<br/>thin HTTP wrappers"]
  end

  openrouter[["OpenRouter model"]]
  reset[["Reset: uv run -m backend.reset"]]
  e2e[["Playwright e2e tests"]]

  handler -->|clicks| dashboard
  dashboard -->|"fetch /api: reads, polling, sign_off, confirm_payment"| proxy
  proxy -->|HTTP| routes
  routes -->|function call| claims
  routes -->|function call| runs
  routes -->|function call| documents
  claims -->|SQL| sqlite
  runs -->|SQL| sqlite

  cli -->|"function call: a capped run"| queuerunner
  cli -->|"function call: one named claim"| runner
  queuerunner -->|"HTTP: start_run, get_instructions, end_run"| routes
  queuerunner -->|"invoke and stream"| queueloop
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

## The API

What changes. Everything else stays as `docs/STATUS.md` lists it. Every operation keeps an `operation_id`, a one-line docstring and no optional inputs.

| Method and path | `operation_id` | Change | Phase |
|---|---|---|---|
| `POST /api/claims/{claim_id}/release` | `release_claim` | Takes `thread_id` and `reason`. Records the failed run, and moves the claim to `waiting` after its first failed run, or `left_for_handler` after its second | 1 |
| `GET /api/claims/{claim_id}` | `get_claim` | Adds `failed_runs`: each with its thread ID, reason and time | 1 |
| `GET /api/documents/{document}/sections` | `list_sections` | New | 1 |
| `GET /api/documents/{document}/sections/{section}` | `read_section` | New | 1 |
| `GET /api/documents/search?query=…` | `search_documents` | New | 1 |
| `POST /api/runs` | `start_run` | New: takes `run_id` and `cap` | 1 |
| `PUT /api/runs/{run_id}/todos` | `write_todos` | New: replaces the run's to-do list. Returns 409 once the run has ended | 1 |
| `POST /api/runs/{run_id}/end` | `end_run` | New: takes `summary`. Returns 409 if the run has already ended | 1 |
| `GET /api/runs/current` | `get_current_run` | New: the latest run with its to-do list, or `null` before the first run | 1 |
| `POST /api/claims/{claim_id}/steps` | `record_step` | Adds the step kind `read` | 2 |
| `GET /api/policy-wording` | `get_policy_wording` | Removed | 2 |
| `GET /api/instructions` | `get_instructions` | Returns `{"queue": …, "claim": …}` | 3 |

## Phase 1: failed runs, documents and runs in the backend

**Builds** the backend's side of the harness: the failure rule and the new state, the document lookups, and runs with their to-do lists. The agent and the dashboard both need these, so they come first. The runner's release call and the dashboard's state labels change with it, so nothing shows a blank badge in between.

- `backend/claims.py`: the `failed_runs` table, the new release rule and the `left_for_handler` state
- `backend/documents.py`: splitting the wording and the manual into sections, reading a section, searching
- `backend/runs.py`: the `runs` and `todos` tables, and starting, writing to and ending a run
- `backend/db.py`: the new tables. They're created with `IF NOT EXISTS`, so the dev database needs no reset
- `backend/main.py`: the routes in the table above
- `agent/main.py`: the runner's release call sends the thread ID and the reason
- `dashboard/src/`: Left for a handler as a state, with its label, Raspberry badge, count and queue card

Success criteria:

- [x] Tests cover the new moves: a claim's first release puts it back in `waiting`, its second moves it to `left_for_handler`, and `start_claim` on a claim left for a handler returns 409. `get_claim` lists both failed runs with their reasons
- [x] Tests show that `record_decision` and `pay_claim` still refuse a second decision or payment on a claim that has been released and started again
- [x] `curl localhost:8000/api/documents/claims_manual/sections` lists the manual's 14 headings, and `…/policy_wording/sections` lists the wording's 12
- [x] `curl localhost:8000/api/documents/claims_manual/sections/9` returns "9. Repeat claims" and its text, and section 15 returns 404. An unknown document returns 404
- [x] `curl "localhost:8000/api/documents/search?query=monkey"` returns manual section 7 with the line about wild animals. (Changed during Phase 1: the first check showed an excerpt cut mid-word, so a long line is now cut at word boundaries around the match.)
- [x] Tests of runs: `start_run`, then two `write_todos` calls, then `get_current_run` returns the second list in order. `end_run` stores the summary and the end time. A later `write_todos` or a second `end_run` returns 409. A second run started becomes the current run
- [x] `get_current_run` returns `null` before any run
- [x] `curl localhost:8000/openapi.json`: every new operation has an `operationId` and a summary, and no parameter or body field is optional
- [x] The backend's log shows the to-do write, the run's start and end, both failed runs and the move to `left_for_handler`, each with its request ID. (Checked on a backend with a scratch database, so the dev database wasn't changed.)
- [x] vitest: a `left_for_handler` claim shows its badge on the queue and its count. (Changed during Phase 1: the e2e landscape-tablet test found five counts too wide for one row at 1024px. Below 1200px they now sit three to a row; below 1000px, two to a row as before.)
- [x] `npm run check` passes

## Phase 2: the claim agent looks things up

**Builds** the claim agent's new tools, middleware, model and instructions. The command line works as before, one claim at a time, so the claim agent can be tested and run live on its own before the queue agent is built on top of it.

- `agent/main.py`:
  - the document tools in place of `get_policy_wording`
  - the claim's own tools tied to its claim
  - `read` steps
  - `ToolRetryMiddleware` and `ModelCallLimitMiddleware`
  - the default model with `require_parameters` and a 60-second timeout
  - the release reason: "ended without a decision" or the error
- `backend/main.py`: the `read` step kind, and `GET /api/policy-wording` removed
- `backend/instructions/claim.md`: written from the wording and the manual. It replaces `backend/instructions.md`, and `GET /api/instructions` keeps its pilot shape until Phase 3
- `docs/SPEC.md`: the manual moves from "Not for now" into the pilot's rules, and decisions follow the wording and the manual. `docs/TECH_STACK.md`: the default model and the agent's middleware

Success criteria:

- [x] A stub run looks up sections (`list_sections`, `search_documents`, `read_section`), then decides and pays. Each `read_section` is recorded as a `read` step named like `Claims manual 9. Repeat claims`
- [x] A stub run's `record_decision` and `pay_claim` take no claim ID and act on the run's own claim. (`get_claim` takes none either, so the agent can't read another claim.)
- [x] A stub tool call whose backend call fails twice with a network error, then succeeds, goes through. One that keeps failing fails the run, and the claim goes back to `waiting` with the error as the reason
- [x] A stub model that never decides is stopped at 30 model calls, and the claim goes back to `waiting` with "ended without a decision" as the reason
- [x] A claim whose second run fails is left `left_for_handler`, and the command line prints that
- [x] `test_model_name`: the default is `deepseek/deepseek-v4.1-flash` with low reasoning effort and `require_parameters`. `MODEL_NAME` overrides it with neither
- [x] No tool returns a whole document, and `data/evals/` is never opened. Tests show that the agent's tools are the eight listed in `docs/STATUS.md`
- [x] Live, after `uv run -m backend.reset`: `uv run -m agent CLM-1020`, the sunglasses taken by a monkey, leaves it `decided` or `waiting_for_signoff`. Its steps show the agent searching or listing the sections and reading manual section 7. The claim page lists the sections read. (Run on 2026-12-07 on a freshly seeded scratch database in place of a reset, so the dev database kept the pilot's state. In 15 seconds the agent listed both documents' sections, read the five its instructions require, searched for "monkey" and read manual sections 7 and 8. It approved $240 under "5. Baggage and Personal Effects" and paid it. Checked by hand against the wording and the manual: a wild animal's taking is accidental loss, so no police report is needed, and the First plan's $500 per-item limit and $0 deductible leave the receipt's $240. The claim page showed the seven Read steps.)
- [x] `npm run check` passes

## Phase 3: the queue agent

**Builds** the queue agent and its harness: the run, the to-do list, handing each claim to a fresh claim agent, the cap, the second try, the check for missed claims and the summary. It also gives the queue agent its instructions and puts both sets of instructions on the Instructions page.

- `agent/queue.py`: `run_queue(run_id, cap)`, the three queue tools and the missed-claims middleware
- `agent/__main__.py`:
  - `uv run -m agent` and `uv run -m agent --cap 5` run the queue agent, printing each claim's one-line report as it comes back, then the summary
  - `uv run -m agent CLM-1001` works one claim
  - The exit status is 1 if any claim the run started failed or was left for a handler
- `backend/instructions/queue.md`, and `GET /api/instructions` returning both documents
- `dashboard/src/`: the Instructions page shows both, read-only
- `docs/SPEC.md`: one run works the queue, the to-do list, the summary and Left for a handler. `docs/TECH_STACK.md`: the two agents

Success criteria:

- [x] **To-do list:** a stub queue run that writes a to-do list, then updates it as it works two claims, leaves the run's list in the backend with both items `done`
- [x] **Cap:** a stub run with a cap of 2 that tries a third claim gets "this run's cap of 2 claims is reached". The third claim and every other claim stay `waiting`. (The refusal is also printed, like any other claim's report.)
- [x] **A failed claim doesn't stop the run:** in a stub run of three claims where the second claim's agent raises, the first and third are decided, and the second's report says it failed and is back in the queue
- [x] **Tried again:** in the same run, the queue agent works the failed claim again and it's decided on its second try
- [x] **Left for a handler:** a claim whose claim agent fails on both tries ends `left_for_handler`, and its report says so
- [x] **The check for missed claims:** a stub run with a cap of 3 tries to finish after 2 claims. The middleware sends it back with a message naming the waiting claims, and it works a third. A stub that tries to finish with a failed claim still waiting is sent back too. A stub that keeps refusing is let go after three reminders, and the command line reports the claims it missed
- [x] The run's summary is the queue agent's final reply, stored by `end_run`. A run whose queue agent raises still ends, with the error in its summary
- [x] `work_claim` on a claim that's already decided returns "not worked" with the reason, and doesn't count against the cap
- [x] The queue agent's system prompt is the served `queue` instructions, and the claim agent's is the `claim` instructions
- [x] Command-line tests: `--cap 5` passes 5, no arguments passes the number of claims waiting, and `CLM-1001` works only that claim. (Added during Phase 3: the exit status is also 1 when the run missed claims, and the queue agent's own backend calls, `list_waiting_claims` and `write_todos`, get the same tool retry as the claim agent's.)
- [x] vitest and e2e: the Instructions page shows both sets of instructions, read-only, at 360, 768 and 1024px
- [x] `npm run check` passes

## Phase 4: the run on the dashboard

**Builds** what the team watches: the current run's to-do list and summary on the queue page, the sections read and the failed runs on the claim page.

- `dashboard/src/api.ts`: the run, its to-do items and the failed runs, typed with no `any`
- The queue page: the "Current run" panel, refreshed with the queue
- The claim page: the sections read in the decision panel, "Read" steps, and for a claim left for a handler, its failed runs
- e2e tests that drive the API in the agent's place: a run whose to-do list changes, then ends with a summary; and a claim released twice

Success criteria:

- [x] vitest covers the run panel (no run yet, running with items in each of the four statuses, ended with its summary), the sections read, and the failed runs on a claim left for a handler. Coverage is 80% or more. (100% of statements. The run's tests are in `RunPanel.test.tsx`, and the sections read and failed runs in `ClaimRuns.test.tsx`, because `ClaimPage.test.tsx` reached the 500-line limit; the claim page's shared test queries moved to `claimPageQueries.tsx`.)
- [x] e2e: with the queue page open, a run started and its to-do list written through the API appear without a reload. An item moved to `done` shows Done on the next refresh, and the summary appears once the run ends
- [x] e2e: a claim released twice shows Left for a handler on the queue and in the counts, and its page lists both failed runs with their reasons. (Its page is checked at the three screen sizes too.)
- [x] e2e: the queue page with a run, and a claim page with sections read, at 360, 768 and 1024px: nothing scrolls sideways and no panel is cut off. (Changed during Phase 4: with a claim left for a handler in the queue, the e2e browser's table needed 936px at 1024px and had 928. Below 1200px the queue's cells now have 8px of side padding in place of 12px.)
- [x] Playwright MCP: screenshots of the run panel in light and dark mode follow the brand, with rounded panels, no one-sided borders and the status colors above. (The first screenshot showed the to-do list in three narrow columns, with items wrapping. It's now two columns at most, each wide enough for an item on one line. A phone screenshot checked the badges stacked above their items.)
- [x] `npm run e2e` passes, and the dev database is the same before and after. (Checked by its SHA-256 hash.)
- [x] `npm run check` passes

## Phase 5: five claims, live, and handover

**Builds** nothing new. It runs the harness as the head of claims operations asked, fixes what that shows, and hands it over. Each live run is reseeded first and capped at five claims, as the brief asks. I'll ask before each live run, because they call a paid model. At DeepSeek V4.1 Flash's prices, I estimate a five-claim run at well under a dollar, but I haven't measured it.

Success criteria:

- [x] Live: with the queue page open in the Playwright MCP, `uv run -m backend.reset` then `uv run -m agent --cap 5` works five claims on its own. The run panel shows the to-do list filling in, then being ticked off, without a reload. Screenshots record it. (Run twice on 2026-12-06, each time on a freshly seeded scratch database in place of resetting the dev database, as the student chose; a new database is seeded just as a reset seeds it. Each run took about 2 minutes, exited with status 0 and logged no warnings. The first run's screenshots showed two problems, fixed before the second: the summary was in Markdown, opening with how the agent decided to stop, and the to-do items' amounts had no thousands separators. The screenshots are in `.playwright-mcp/`, which git ignores.)
- [x] The command line prints five one-line reports, then the summary
- [x] `curl localhost:8000/api/claims`: exactly five claims have left `waiting`, and 20 are still `waiting`. Each of the five is `decided`, `waiting_for_signoff` or `left_for_handler`. None is `in_progress`, and no payout over $1,000 was paid. (Both runs: three `decided` and two `waiting_for_signoff`.)
- [x] `curl localhost:8000/api/runs/current`: every to-do item is `done` or `left_for_handler`, the run has ended, and the summary names what was decided
- [x] Playwright MCP: each of the five claim pages shows its steps, including at least one Read step, and its decision panel lists the sections read. (All five, in both runs, checked with a Playwright script using the e2e tests' locators: 6 to 11 Read steps each, and the same sections listed in the decision panel. Screenshot of CLM-1011.)
- [x] Two of the five decisions, checked by hand against the wording and the manual (not `data/evals/`), have a reason and a section that match. Anything wrong goes under Known issues in `docs/STATUS.md`, as in the pilot. The pilot's Known issues are rechecked: any of the five that shows one again is noted there. (CLM-1008 and CLM-1011, the two the pilot got wrong, are right in both runs. None of the five showed a known issue again; the recheck is noted in `docs/STATUS.md`.)
- [x] `docs/SPEC.md`, `docs/TECH_STACK.md` and `docs/STATUS.md` describe the product as it now is. `docs/STATUS.md` lists `uv run -m agent`, `uv run -m agent --cap 5` and `uv run -m agent CLM-1001`, each checked as written. (Except `uv run -m agent` with no cap. As the student chose, it wasn't run live on all 25 claims: it differs from `--cap` only in setting the cap to the number waiting, which its unit test covers. `uv run -m agent CLM-1001` was run live on a fresh database, and on a decided claim, where it's refused before any model call and exits with status 1.)
- [x] `docs/ARCHITECTURE.md` matches the finished code, and its mermaid diagram renders. (It matches the code; Phase 5 changed no components or calls. The render isn't checked: rendering it with mermaid-cli was denied in this session, so the student checks it in a Markdown preview.)
- [x] `npm run check` passes in full. (120 Python tests at 99.31% coverage, 90 vitest tests at 100% of statements, and 17 e2e tests; the dev database's hash is the same before and after.)

## Decisions confirmed

The brief didn't settle these. The recommendations were accepted on 2026-12-06, and the plan follows them.

1. **A claim left for a handler gets no handler action in this build.** The brief says such a claim "is left for a handler" but asks for no handler action. This build adds only the state and what the dashboard shows for it. Deciding the claim by hand, or sending it back to the queue, would be a new feature to brief separately. Until then, `uv run -m backend.reset` is the only way out of the state in development.
2. **Failed runs count across runs, not per run.** A claim that failed once yesterday and fails again today is left for a handler. That's the reading of "a claim that fails twice". Counting per run would let a claim fail forever across runs.
3. **A named claim skips the queue agent.** `uv run -m agent CLM-1001` runs the claim agent directly, with no to-do list and no run on the queue page. A run of one claim through the queue agent would add a model call and a to-do list of one, for no benefit.
4. **`GET /api/policy-wording` is removed.** Nothing uses it once the claim agent reads sections. Keeping it would leave a way to hand the agent the whole document.

## Not in this build

- **A calculation tool, and the other Known issues from the pilot.** The brief doesn't ask for them. They're rechecked in Phase 5 and stay listed in `docs/STATUS.md`.
- **Surviving a killed process.** If the agent's process is killed mid-claim, that claim stays `in_progress` and the run stays "running". The `finally` that releases a claim and ends a run handles every error short of that. Durable state is Week 2 Day 3's brief.
- **Working claims in parallel,** and evaluations against `data/evals/`. These are Week 2's briefs.
- **Sign-in, real payments and messages to customers,** as in `docs/SPEC.md`.
