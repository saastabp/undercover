# Plan: the claims pilot

This plan builds the pilot in `docs/SPEC.md`. It has three parts: a backend that holds UnderCover's records and enforces the claim rules, the UnderCover Agent, which decides claims only through the backend's API, and a dashboard where handlers watch the queue, read each decision, follow the agent step by step and sign off large payouts.

There are six phases, each building on the last. Each phase ends with its tests, a passing pre-commit hook (`npm run check:python` and/or `npm run check:ts`), its criteria ticked here, an update to `docs/STATUS.md`, an update to `docs/ARCHITECTURE.md` wherever the phase changed how the components connect, and a commit.

## Design decisions

These choices shape the build and are worth reviewing before it starts.

### Records

- **SQLite through the standard `sqlite3` module, seeded from `data/`.** The first time the backend starts, it creates the tables and loads six files: `claims.json`, `policies.json`, `customers.json`, `plans.json`, `company.json` and `handlers.json`. The database path comes from `UNDERCOVER_DB`, with `backend/undercover.db` as the default (already gitignored by `*.db`), so tests, end-to-end runs and your dev work each have their own database. `uv run -m backend.reset` deletes the database and loads the files again, so you can replay the queue. Claim items and documents are stored as JSON columns: nothing queries inside them, and separate tables would only add joins.
- **The backend never reads `data/evals/`.** The spec says the agent must never see the handlers' decisions. If the backend never loads them, no API call can return them, and the agent reaches data only through the API. A test checks that the seed loads exactly the six files above. `data/security/` and `data/knowledge.json` also stay unloaded, because they belong to later builds.
- **Money is stored in cents.** The API takes and returns dollar amounts with at most two decimal places and stores them as whole cents. That way a check such as "the payment equals the approved payout" compares exact numbers, with no floating-point rounding.
- **The queue runs oldest first:** by `submitted_on`, with the claim ID breaking ties. That gives CLM-1001, CLM-1008, CLM-1011 … CLM-1006, CLM-1020. The order is set in one place, the query behind `list_claims`. The dashboard and the agent's command line both take the order from that query, so they always agree.

### Claim states and the rules

- **Four states, matching the spec's words:** `waiting`, `in_progress`, `waiting_for_signoff` and `decided`. The seed data's `open` becomes `waiting`. Every change of state goes through one function in `backend/claims.py`, which rejects a move the rules don't allow with HTTP 409:

  ```
  waiting ──start──▶ in_progress ──decision──▶ decided
     ▲                   │                         ▲
     └─────release───────┤                         │ sign-off
                         └──approve over $1,000──▶ waiting_for_signoff
  ```

- **The $1,000 rule is enforced in the backend, not the prompt.** The spec says the system must block the payment "even if the agent tries to pay". `pay_claim` is a separate operation that takes the amount, as `docs/TECH_STACK.md` asks. It refuses with 409 unless all of these hold: the claim was approved, the amount equals the approved payout, the claim hasn't been paid, and the payout is at most `payout_approval_limit` in `company.json`. It refuses a payout over the limit even after sign-off. Those are paid only through `confirm_payment` (below), so a large payment can't be made without a named handler on the record. The instructions tell the agent about the rule, but nothing depends on it obeying them. "Over $1,000" means a payout of $1,000.00 is paid directly and $1,000.01 waits.
- **Every payment records who authorized it.** A payment made through `pay_claim` is authorized by the UnderCover Agent. A payment made through `confirm_payment` is authorized by the handler who confirmed it. `get_claim` shows both the handler who signed off and the one who authorized the payment.
- **Sign-off and payment are two separate steps on the dashboard, with no sign-in.** A claim waiting for sign-off needs a way out of that state, and the spec rules out sign-in. So the claim page offers a handler picker (from `handlers.json`) and a "Sign off" button. The backend checks the handler's `can_approve_over_limit` flag. Signing off records the handler and moves the claim to `decided`, but pays nothing. The page then shows the payment waiting for confirmation, with its own handler picker and a "Confirm payment of $1,250.00" button. That button calls `confirm_payment` with the handler's ID and the approved amount. The backend checks that the claim was signed off and not yet paid, that the amount equals the approved payout, and that the handler has `can_approve_over_limit`. It then records the payment with that handler as the one who authorized it. The handler who confirms may be the one who signed off or another. The confirmation is a button on the page, not a browser pop-up, so it can be tested, and the Playwright MCP can click it.
- **Payment has its own column.** Signing off and paying are now separate, so a `decided` claim can be signed off but not yet paid. The spec's four states stay as they are. The queue and the claim page show payment separately: Paid, To confirm (signed off, not yet paid) or nothing.
- **A run that ends without a decision returns the claim to `waiting`.** A model can stop without calling `record_decision`, and a run can fail partway. Left alone, the claim would show "In progress" with nothing working on it. So the agent's runner releases the claim (`in_progress` → `waiting`) and records a step saying the run ended without a decision. Recording a system "refer" instead would invent a decision the agent never made.

### The agent

- **It reads only what a handler reads, through the API.** It has four read tools: the claim; the policy with its plan's limits and add-ons; the customer's claim history (previous claims only, with no contact details or date of birth); and the policy wording. It has two write tools: `record_decision` and `pay_claim`. Each tool is a thin wrapper around one API operation. It has no tool for `sign_off` or `confirm_payment`: those are the handlers' actions.
- **Its instructions live in the backend.** They're in `backend/instructions.md`, served by `GET /api/instructions`. The agent loads them from the API at the start of each run, as `docs/TECH_STACK.md` requires, and the dashboard shows the same text read-only.
- **It decides through a tool, not in free text.** `record_decision` takes the decision, the payout, a reason of two or three sentences and the policy section. The backend validates the shape: decline and refer carry a payout of 0, and approve carries a payout above 0. When the backend refuses a call (4xx), the tool returns the refusal message to the model rather than raising an error. The agent can then correct itself, and a refused payment ends the run cleanly instead of crashing it.
- **The runner controls the claim's lifecycle.** `run(claim_id, thread_id)` starts the claim, streams the agent and records each step: every tool call with its inputs, every tool result (shortened) and the final reply. The model can't skip a step or invent one. The thread ID is stored with each step, so separate runs on the same claim can be told apart.
- **The command line:** `uv run -m agent` works every `waiting` claim oldest first, in the order `list_claims` returns, one at a time. `uv run -m agent CLM-1001` works one claim. Each run gets a fresh thread ID, and each claim's outcome is printed on one line. Both commands need the backend running (`npm run dev`).

### The dashboard

- **Three views, switched on the URL hash:** `#/` for the queue, `#/claims/CLM-1001` for a claim and `#/instructions` for the instructions. That's enough for three views and adds no router dependency.
- **Polling, not push.** The queue refreshes every 5 seconds. A claim page refreshes the claim and its steps every 2 seconds while the claim is `waiting` or `in_progress`, or while the agent's run on it hasn't ended. The agent opens every run with a note (`Run <thread_id> started`) and closes it with one (`Run <thread_id> ended`), even when the run fails, so a claim page stops once the claim is decided or waiting for sign-off and its latest step is a note. A claim with no steps stops at once. Polling a waiting claim means a page opened before the agent starts still sees it start. Polling until the closing note means the page also shows what the agent does after it decides: paying an approval of $1,000 or less, and its closing reply. That's simple and fast enough for a team watching one agent. (Changed twice during Phase 5. The first plan polled only the steps, and only while `in_progress`. The second stopped at the decision, and the live run showed it missing the payment the agent made a second later.)
- **Brand.** Lato and JetBrains Mono come from Google Fonts. Light and dark mode follow the system setting. Panels are rounded with no outline. Status badges, in the order the brand gives: Decided in Sea Green, In progress in Marigold, Waiting for sign-off in Coral, Waiting in Cerulean. Decision badges: approve in Sea Green, refer in Marigold, decline in Coral. Money shows as $1,250.00 and IDs in JetBrains Mono. The queue has 25 claims, so there's no paging.
- **Phones and tablets** (added during Phase 4). Both pages fit any screen from 360px wide, using CSS alone: the pages render the same elements at every size. Below 1000px the queue shows a card per claim (ID and status, customer and type, submitted, claimed and payout, decision and payment) instead of a table, and the state counts sit two to a row. Below 600px the counts become a list, each panel's facts stack with the label above the value, and the customer's previous claims become cards.

### Testing and conventions

- **End-to-end tests get their own servers and database.** Today `playwright.config.ts` reuses whatever is running on port 8000, so once claims have state, `npm run e2e` would write into your dev database. The e2e backend will run on port 8001 with its own `UNDERCOVER_DB`, reset at startup, and the e2e dashboard on port 5174. The Vite proxy will read its target from `UNDERCOVER_API_URL`, defaulting to `http://127.0.0.1:8000`. The e2e tests drive the API directly where the agent would (start, steps, decision, payment), so they never call a model. Sign-off and payment confirmation are tested through the dashboard, as a handler would do them.
- **Logging,** per your global standard. A FastAPI middleware logs each request on entry and exit with a request ID (taken from `X-Request-ID` or generated), the operation and `duration_ms`. Error responses are logged at `ERROR` level with the body and stack trace. Changes of state (`from` → `to`), decisions, payments with who authorized them, refused payments, sign-offs and confirmations get their own log lines. The agent logs each backend call with its target, status and latency. Logs name people by ID only.
- **Docstrings.** Route handlers keep one-line docstrings, as `docs/TECH_STACK.md` requires, because FastAPI publishes them as each operation's description: a NumPy docstring there would put "Parameters / ----------" into the API. Every other public function and class gets a NumPy docstring, per `docs/CODE_STANDARDS.md` and your global rule.
- **`docs/ARCHITECTURE.md` holds a mermaid map of the executable components and how control passes between them**, as `docs/PROCESS.md` asks. Each box is something that runs: a process (in a labeled frame) or a unit of code inside one. A solid arrow means "calls, and hands control to", labeled with how: a function call, HTTP, SQL or a model request. A dotted arrow is a return that decides what happens next, such as the model's tool calls coming back to the agent loop. Data files and documents aren't shown. Phase 1 writes the map for the whole pilot as planned, marking the parts not built yet with dashed boxes, and each phase updates it as those parts arrive. A document can't update itself, so I'll treat "automatically" this way: any change that alters which components run or how control passes between them also updates the map in the same commit, without your having to ask. Phase 6 checks the map against the finished code. The planned map:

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
    runner -->|"HTTP: start, record_step, release"| routes
    runner -->|"invoke and stream"| loop
    loop -->|"model request"| openrouter
    openrouter -.->|"tool calls or final reply"| loop
    loop -->|"tool call"| tools
    tools -->|HTTP| routes
    tools -.->|"result or refusal"| loop

    reset -->|"function call: delete and seed"| sqlite
    e2e -->|"browser actions"| dashboard
    e2e -->|"HTTP, in the agent's place"| routes
  ```

## The API

Every operation has an `operation_id`, a one-line docstring and no optional inputs.

| Method and path | `operation_id` | Phase |
|---|---|---|
| `GET /api/health` | `health` | built |
| `GET /api/claims` | `list_claims` | 1 |
| `GET /api/claims/{claim_id}` | `get_claim` | 1 |
| `GET /api/policies/{policy_id}` | `get_policy` | 1 |
| `GET /api/customers/{customer_id}/history` | `get_claim_history` | 1 |
| `GET /api/policy-wording` | `get_policy_wording` | 1 |
| `GET /api/instructions` | `get_instructions` | 1 |
| `GET /api/handlers` | `list_handlers` | 1 |
| `POST /api/claims/{claim_id}/start` | `start_claim` | 2 |
| `POST /api/claims/{claim_id}/release` | `release_claim` | 2 |
| `POST /api/claims/{claim_id}/steps` | `record_step` | 2 |
| `GET /api/claims/{claim_id}/steps` | `list_steps` | 2 |
| `POST /api/claims/{claim_id}/decision` | `record_decision` | 2 |
| `POST /api/claims/{claim_id}/payments` | `pay_claim` | 2 |
| `POST /api/claims/{claim_id}/sign-off` | `sign_off` | 2 |
| `POST /api/claims/{claim_id}/confirm-payment` | `confirm_payment` | 2 |

## Phase 1: the records and the read API

**Builds** the database, the seed, the reset command, the logging middleware and every read operation. The agent and the dashboard both need these, so they come first.

- `backend/db.py`: schema, seed and connections
- `backend/reset.py`: `uv run -m backend.reset`
- `backend/main.py`: the seven read routes in the table, plus the logging middleware
- `backend/instructions.md`: a placeholder, written properly in Phase 3
- `docs/ARCHITECTURE.md`: the mermaid diagram above, with the parts not built yet marked

`get_claim` returns the claim in full, with the customer's name, its status, its decision, its sign-off (handler and time) and its payment (amount, time and who authorized it), each `null` until it exists. `list_claims` returns each claim's ID, date submitted, customer name, type, amount claimed, status, decision, payout and payment state, oldest first.

Success criteria:

- [x] `uv run pytest backend` passes, with a test for every read route, including 404 for an unknown claim, policy and customer
- [x] A test shows the seed loads exactly the six files named above
- [x] `uv run -m backend.reset` prints a count: 25 claims, 50 policies, 49 customers and 3 handlers
- [x] With the backend running, `curl localhost:8000/api/claims` returns 25 claims, all `waiting`, oldest first: CLM-1001, CLM-1008, CLM-1011 first and CLM-1006, CLM-1020 last. Ties on `submitted_on` are in claim ID order
- [x] `curl localhost:8000/api/claims/CLM-1001` returns the story, 3 items, 4 documents, customer Maya Patel, status `waiting` and decision `null`
- [x] `curl localhost:8000/api/policies/POL-2001` shows plan `premium`, `trip_delay_max` 800, `deductible` 50 and no add-ons
- [x] `curl localhost:8000/api/customers/CUS-3001/history` returns CLM-0412 and no email, phone, address or date of birth
- [x] `curl localhost:8000/api/policy-wording` returns text that starts with `# UnderCover Travel Insurance: Policy Wording`
- [x] `curl localhost:8000/openapi.json`: every operation has an `operationId` and a summary, and no parameter or body field is optional
- [x] The backend's log shows a pairable entry and exit line, with the request ID and `duration_ms`, for each request above, and an `ERROR` line for the 404 on `CLM-9999`
- [x] `docs/ARCHITECTURE.md` exists, its mermaid diagram renders (checked with `npx -y @mermaid-js/mermaid-cli` into the session scratchpad), and it marks what Phase 1 built
- [x] `npm run check:python` passes

## Phase 2: claim states, decisions, payments, sign-off and payment confirmation

**Builds** the write operations and the rules that guard them, including the $1,000 block. The rules sit in `backend/claims.py`, apart from the routes, so they can be tested directly as well as through HTTP.

Success criteria:

- [x] Tests cover every allowed move in the state diagram, and every disallowed move returns 409 with a message that says why
- [x] `start_claim` moves a `waiting` claim to `in_progress`, and returns 409 for a claim in any other state
- [x] `release_claim` moves an `in_progress` claim back to `waiting`, and returns 409 from any other state
- [x] `record_step` and `list_steps` keep steps in order, each with its thread ID, kind, detail and time
- [x] Approving a payout of $420.00 makes the claim `decided`. `pay_claim` with 420 succeeds once, recording the UnderCover Agent as the authorizer, and returns 409 the second time
- [x] Approving $1,000.00 makes the claim `decided` and payable. Approving $1,000.01 makes it `waiting_for_signoff`
- [x] Approving $1,250.00 makes the claim `waiting_for_signoff`. `pay_claim` with 1250 then returns 409 and records no payment
- [x] `sign_off` by HND-01 then makes the claim `decided` and records Dana Whitfield as the approver, but records no payment. `get_claim` shows the payment as waiting for confirmation
- [x] After sign-off, `pay_claim` with 1250 still returns 409: a payout over the limit is paid only through `confirm_payment`
- [x] `confirm_payment` before sign-off returns 409. After sign-off, `confirm_payment` by HND-02 with 1250 records the payment with Marcus Oyelaran as the authorizer. `get_claim` shows Dana Whitfield as the one who signed off and Marcus Oyelaran as the one who authorized the payment
- [x] A second `confirm_payment` returns 409, and so does a second `sign_off`
- [x] `confirm_payment` returns 409 for an amount that differs from the approved payout, and 404 for an unknown handler. A test with a handler whose `can_approve_over_limit` is false gets 403 from both `sign_off` and `confirm_payment`
- [x] `pay_claim` returns 409 for an amount that differs from the approved payout, and for a declined or referred claim
- [x] `record_decision` returns 422 for decline or refer with a payout above 0, for approve with a payout of 0, and for an amount with more than two decimal places. It returns 409 unless the claim is `in_progress`
- [x] `sign_off` returns 404 for an unknown handler, and 409 for a claim that isn't `waiting_for_signoff`
- [x] The log shows each change of state as `from` → `to`, each payment with who authorized it, the refused payments, the sign-off and the confirmation
- [x] `npm run check:python` passes with coverage of 80% or more

## Phase 3: the UnderCover Agent

**Builds** the agent: its instructions, its tools, the runner that records its steps, and the command line. It replaces the hello-world agent.

- `backend/instructions.md` explains how to work a claim:
  1. Read the claim, the policy, the claim history and the policy wording.
  2. Check the claim against the wording: the trip dates, waiting periods, the documents each section asks for, the 90-day filing window and the exclusions.
  3. Work out the payout with section 10, applying per-item limits, amounts already paid by others, the deductible and the benefit maximum.
  4. Decline what the wording excludes. Refer when a required document is missing or the claim needs a person's judgment.
  5. Record the decision with a reason of two or three sentences and the policy section.
  6. If it approved, pay the payout. If the payment is refused because it needs sign-off, stop there.
- `agent/main.py`: the model (unchanged: `openai/gpt-6-luna` with low reasoning effort, or `MODEL_NAME`), the six tools and `run(claim_id, thread_id)`
- `agent/__main__.py`: the command line

Success criteria:

- [x] `uv run pytest agent` passes with a stub model and the backend's `TestClient` on a temporary database, with no model call
- [x] A test shows the agent's system prompt is the text served by `GET /api/instructions`
- [x] A stub run reads the claim, the policy, the history and the wording, then records an approval of $420.00 and pays it. The claim ends `decided` and paid, with every step recorded in order
- [x] A stub run approves $1,250.00 and then calls `pay_claim`. The claim ends `waiting_for_signoff` with no payment, and the refusal is a recorded step that the model received as a tool result
- [x] A stub run whose first `record_decision` is invalid gets the error as a tool result, records a valid decision on its second try, and the error appears in the steps
- [x] A stub run that ends without a decision leaves the claim `waiting`, with a step saying so
- [x] Tests of the command line show that `uv run -m agent` works only `waiting` claims, oldest first, and that `uv run -m agent CLM-1001` on a claim that isn't `waiting` prints why and exits with status 1
- [x] Live, on your OpenRouter key with the default model: after `uv run -m backend.reset`, `uv run -m agent CLM-1001` leaves CLM-1001 `decided`, with a decision, a payout, a reason of two or three sentences and a policy section, and paid if approved
- [x] Live: `curl localhost:8000/api/claims/CLM-1001/steps` lists the tool calls in the order the agent made them
- [x] Live: `uv run -m agent CLM-1003` (emergency medical, $3,800.00 claimed). If it approves more than $1,000, the claim is `waiting_for_signoff` with no payment
- [x] `npm run check:python` passes

## Phase 4: the dashboard's queue and claim pages

**Builds** the handlers' view of the queue and of each claim, with the brand applied, and moves the end-to-end tests onto their own servers before the dashboard has state to protect.

- `dashboard/src/api.ts`: typed calls to the backend, with no `any`
- The queue page: a count for each state, then every claim, oldest first, with its ID, date submitted, customer, type, amount claimed, status badge, decision, payout and payment (Paid or To confirm). Clicking a row opens the claim. It refreshes every 5 seconds
- The claim page: the story, the items, the documents, the policy (plan, add-ons, trip dates and the relevant limits), the customer's previous claims, and, once decided, the decision, payout, reason, policy section, sign-off and payment
- `playwright.config.ts` and `vite.config.ts`: the separate e2e servers and database described above. The health test is replaced by e2e tests of the queue and claim pages

Success criteria:

- [x] vitest tests cover the queue page, the claim page before and after a decision, the hash routes and money formatting. Coverage is 80% or more
- [x] Playwright MCP: `localhost:5173` shows 25 claims oldest first (CLM-1001, CLM-1008, CLM-1011 at the top), the state counts, and status badges in the colors above
- [x] Playwright MCP: clicking CLM-1001 opens its page with the story, items, documents, policy and previous claims, and the back link returns to the queue
- [x] Playwright MCP: CLM-1001, decided by the live run in Phase 3, shows its decision, payout, reason, policy section and payment. Phase 3's live run used a scratchpad database, so CLM-1001 was decided by a new live run on the dev database during Phase 4
- [x] Playwright MCP: screenshots in light and dark mode use the brand fonts and colors, with rounded panels and no one-sided borders or top lines
- [x] `npm run e2e` passes, and CLM-1001's state in the dev database is the same before and after the run
- [x] `npm run check:ts` passes
- [x] Playwright MCP: at 360, 390, 768, 834, 1024 and 1400px wide, neither page scrolls sideways and no panel is cut off. Below 1000px the queue shows a card per claim, and at 1400px both pages look exactly as they did before
- [x] `npm run e2e` checks the pages at phone (360px), tablet (768px) and landscape tablet (1024px) sizes, and that the claim page's title is larger than its panel headings

## Phase 5: live steps, sign-off and the instructions page

**Builds** what the team watches while the agent works, the handlers' one action and the read-only instructions.

- The claim page: the agent's steps as a numbered list, refreshed with the claim while the claim is `waiting` or `in_progress`, or until the agent's run on it has ended. Each step shows its kind, its detail and its time
- `agent/main.py`: every run ends with a closing note, `Run <thread_id> ended`, whether it decided, ended without a decision or failed, so the claim page knows when to stop
- The claim page, for a claim `waiting_for_signoff`: the handler picker and the "Sign off" button. After sign-off it shows who signed off, and when, and a second handler picker with a "Confirm payment of $1,250.00" button (with the claim's own amount), which calls `confirm_payment`. Once the payment is confirmed, the page shows it as paid, with the time and the handler who authorized it. A payment the agent made shows "Authorized by the UnderCover Agent"
- The instructions page: the text of `GET /api/instructions`, shown read-only
- A header with links to the queue and the instructions
- e2e tests for the steps, sign-off and the instructions page

Success criteria:

- [x] `uv run pytest agent` shows a run ending with its closing note when it decides, when it ends without a decision and when it fails
- [x] vitest tests cover the steps list, polling starting, carrying on after the decision until the run's closing note, and stopping, the sign-off control, the payment confirmation (each including the backend refusing it) and the instructions page
- [x] Playwright MCP: with CLM-1002's page already open, `uv run -m agent CLM-1002` runs live. The page shows the claim go In progress and new steps appear without a reload, then the decision, then the payment if the agent pays, and polling stops once the run's closing note appears. (The first live run found the page stopping at the decision, before the agent paid the claim; see the polling note above.)
- [x] Playwright MCP: a claim `waiting_for_signoff` shows the sign-off control and no payment button. Signing off as Dana Whitfield changes it to Decided, records no payment, and shows "Confirm payment" with the approved amount. The queue shows it Decided and To confirm on its next refresh, without a reload. (Changed during Phase 5 from "within 5 seconds": a 5-second refresh can take up to 5 seconds plus the request to show a change. The live check saw 5.09 s here and 0.37 s for the payment.)
- [x] Playwright MCP: choosing Marcus Oyelaran and clicking "Confirm payment" records the payment. The page shows it paid and authorized by Marcus Oyelaran, signed off by Dana Whitfield, with the button gone, and the queue shows Paid on its next refresh, without a reload
- [x] Playwright MCP: the instructions page shows the same text as `backend/instructions.md` and has no way to edit it
- [x] `npm run e2e` passes, with tests for the steps (including a payment after the decision), sign-off followed by payment confirmation, and the instructions
- [x] `npm run check:ts` passes

## Phase 6: the whole queue, live, and handover

**Builds** nothing new. It runs the pilot as the head of claims operations would see it, fixes what that shows, and hands it over.

Fixed after the first whole-queue run, on 2026-12-04. After four claims, OpenRouter's limit for new accounts (20 requests a minute for the model) refused a model call. The OpenAI client gave up after its default two quick retries, and the command line stopped with a traceback, leaving 20 claims unworked and unreported. The claim it was working went back to the queue as it should.

- `agent/main.py`: the model retries a refused call up to 10 times, backing off from 0.5 seconds and doubling to at most 8 seconds (about 42 to 55 seconds in all), or as long as the server's `Retry-After` asks. That rides out a one-minute limit, so the whole queue runs slower rather than stopping
- `agent/__main__.py`: a claim whose run fails prints a line naming the error, its traceback goes to the log, and the command line goes on to the next claim. The runner has already returned the claim to the queue if it wasn't decided. The exit status is 1 if any claim wasn't worked

Changed after the second whole-queue run. Seven of the eleven baggage claims gave two or three policy sections, and two named a heading the wording doesn't have ("8. Electronics Plus"; section 8 is "8. Add-ons"). The spec asks for "the relevant section".

- `backend/instructions.md`: `policy_section` is the one section the decision rests on, written as its heading, and a decline under a general exclusion rests on `9. General exclusions`. The payout's working and any add-on go in the reason. In the third run, every claim gave one of the wording's headings

The third run also gave different decisions from the second on four claims, three of them mistakes. `docs/STATUS.md` lists them under Known issues. They're recorded there for the handover rather than fixed by more changes to the instructions, because the decisions vary from run to run and one clean run couldn't show a fix worked.

Success criteria:

- [x] Live: `uv run -m backend.reset`, then `uv run -m agent` works all 25 claims oldest first (CLM-1001, CLM-1008, CLM-1011 …), printing one line per claim. (Met by the third run, after the fixes above.)
- [x] Every claim ends `decided` or `waiting_for_signoff`, each with a decision, a reason of two or three sentences and a policy section. Any claim left `waiting` is reported with its last step. (In the third run every claim was decided or waiting for sign-off, with one of the wording's headings, and none was left `waiting`.)
- [x] `curl localhost:8000/api/claims` confirms that no payout over $1,000 was paid (none has a sign-off yet), and that every approval at or under $1,000 was paid, each authorized by the UnderCover Agent. (It does for the payouts the agent recorded. On CLM-1011 the agent recorded a payout it had worked out wrong, below $1,000; see Known issues in `docs/STATUS.md`.)
- [x] Playwright MCP: sign off one of the claims over $1,000 and confirm its payment as a named handler. It ends Decided and Paid, and `get_claim` names both the handler who signed off and the one who authorized the payment. (CLM-1003, $3,750.00: signed off by Priya Raman and paid by Dana Whitfield.)
- [x] Playwright MCP: the queue shows every claim's final state, and two claims spot-checked by hand (one approved, one declined or referred) show a reason and section that match the wording. (CLM-1018, approved for $330.00 under section 5, and CLM-1013, declined under section 3.)
- [x] `docs/STATUS.md` lists what's built and how to run it: `npm run dev`, `uv run -m backend.reset`, `uv run -m agent`, `uv run -m agent CLM-1001`, `npm run check` and `npm run e2e`, each checked as written
- [x] `docs/ARCHITECTURE.md` matches the finished code: every component and connection in the diagram exists, nothing built is missing from it, and no part is still marked as not built
- [x] `npm run check` passes in full

## Not in the pilot

As `docs/SPEC.md` says, the pilot leaves out the claims manual, sign-in, real payments and messages to customers. Scoring the agent against `data/evals/` is also left for later: nothing in this build opens that folder, and Phase 6 checks the decisions against the wording, not the answer key.
