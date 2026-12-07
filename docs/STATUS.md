# Status

The pilot is built: all six phases of `docs/PLAN.md` are done. The harness (`docs/PLAN_HARNESS.md`) is built: all five phases are done. The review fixes, code cleanup, and queue filters and pages (`docs/PLAN_CLEANUP.md`) are done: all seven phases. `docs/ARCHITECTURE.md` maps the components and how control passes between them.

## The review fixes and cleanup

- **Phase 1, the bugs.** Four fixes from the code review of the harness:
  - The queue agent's claims are worked one at a time, even when it asks for several in one turn. Its tool calls run at once, and before this fix the cap check couldn't see claims still being worked, so a run capped at one claim could work three. A refusal at a cap of one now reads "this run's cap of 1 claim is reached".
  - A run stopped by Ctrl-C records "The run was stopped by KeyboardInterrupt" as its failed run's reason, and as a queue run's summary. Before, it recorded "The run ended without a decision". The claim is still released, and the program still stops.
  - A claim's page refreshes until it sees the run's closing note, `Run <thread_id> ended`, matched exactly. Before, it stopped at any note, so after a failed run it could stop at the release note just before the closing note.
  - `start_run` inserts with `ON CONFLICT DO NOTHING`, so the check for a run that already exists and the insert are one statement.

  A killed agent process is now listed under Known issues.
- **Phase 2, the backend's layout.** The API is unchanged. Its schema parses to the same JSON as before; only the order of two operations in it moved, so `/docs` now lists `list_handlers` before `get_instructions`. The code moved:
  - `backend/main.py` holds only the app, its startup, the request-logging middleware, the error handlers and the health check.
  - Each area's routes are an `APIRouter` in `backend/routes/`: `claims.py`, `records.py`, `documents.py` (which also serves the instructions) and `runs.py`. `backend/routes/__init__.py` holds the database dependency they share. No route runs SQL.
  - `backend/records.py` reads policies, customers' claim history and the handlers, with the SQL that was in the routes.
  - `backend/schemas.py` holds the request models and, as `Literal` types, the claim states, decision kinds, payment states, step kinds, to-do states and document names. The rule modules' constants are typed with them.
  - `backend/errors.py` holds `RuleError`, which replaces `ClaimError` for claims and runs alike.
  - `backend/db.py` gains `now()`, which replaces the two copies of `_now()`. `backend/documents.py` names the instruction files.
  - Every backend log line carries its request ID, set by a log record factory in `backend/logs.py` and printed by the log format, as in `INFO undercover.claims request_id=req-7 claim.status claim_id=CLM-1008 from=waiting to=in_progress`. No log call passes it any more.

  `tests/test_layers.py` checks that each module imports only from the layers below its own (see `docs/PLAN_CLEANUP.md`), and fails on a module with no layer. `tests/` is checked by pytest, ruff, pyright and the pre-commit hook like the packages.
- **Phase 3, response models.** Every operation declares a Pydantic response model in `backend/schemas.py`, from `ClaimSummary` and `Claim` to `Run` and `Health`, and the record modules return the models in place of dicts, so pyright checks each shape from the SQL to the route. FastAPI checks every response against its model and publishes the schemas. Every field is required, `null` where it has no value. Each model lists its fields in the order the API already used, so 151 of 153 calls compared before and after returned the same JSON text. The two that differ are policies whose add-on doesn't raise the electronics limit: each add-on now carries `"electronics_per_item_limit": null`, where before the key was left out. The dashboard's claim page now looks for the add-on whose limit is a number. Before, it looked for one where the key was present, which would have picked the wrong add-on once the key arrived as `null`.
  - `backend/claims.py`'s `Decision`, the decision the agent sends, is now `NewDecision`, so it doesn't clash with the response model `Decision`. `record_step` returns the step the database stored, with `INSERT … RETURNING`.
  - `uv run -m backend.openapi` writes the schema to `backend/openapi.json`, which is committed. A test fails while the file is out of date, and names the command. Two more tests check that every operation answers with a named schema and that every field of every schema is required.
  - The claim page's policy tests moved to `dashboard/src/ClaimPolicy.test.tsx`, which keeps `ClaimPage.test.tsx` under the 500-line limit.
- **Phase 4, the agent's layout.** `agent/main.py` held both agents' shared code. It now holds the claim agent alone, and the shared code has modules of its own:
  - `agent/api.py`: the backend client and the agent's view of the backend. The URL comes from `UNDERCOVER_API_URL`, like the dashboard's proxy. The module also holds the agent's copies of the backend's names, and `TypedDict`s for the fields of a claim it reads.
  - `agent/llm.py`: the model.
  - `agent/report.py`: the one-line reports, the notes recorded on a claim, and the text of a failed run.

  Other changes:
  - `work_one()` works one claim and turns any outcome into its report, for both the queue agent and the command line, which each did that themselves.
  - The runner now logs a failed run with its traceback and returns the claim, so a failed run gets an exit log too. An interruption such as Ctrl-C still stops the program.
  - `.env` is loaded by the command line, not on import.
  - A claim left for a handler says how many times it failed, counted from its failed runs rather than written as "twice". With today's limit of two, the text is the same.
  - Tests:
    - `agent/tests/test_contract.py` checks the agent's copies against `backend/schemas.py`.
    - The command line's tests are in `agent/tests/test_cli.py`.
    - The shared builders are in `agent/tests/stubs.py`.
  - Each module logs under its own name: `undercover.agent.claim`, `.queue`, `.api` and `.cli`.
- **Phase 5, the dashboard on generated types.** The dashboard looks and works as before: screenshots of the queue, a decided claim and a claim left for a handler, at 1400px and 360px in light and dark mode, match those taken before the phase pixel for pixel. The code moved:
  - `dashboard/src/schema.ts` is generated from `backend/openapi.json` by `openapi-typescript`, and `api.ts` takes every type from it, under the names the components already used. The sign-off and payment confirmation request bodies are typed from it too. A field renamed in a response model now fails `tsc` wherever the dashboard reads it.
  - `npm run api:types` writes both files. `npm run check:ts` fails while `schema.ts` is out of date, and the pre-commit hook runs the same check when `backend/openapi.json` changes. ESLint and prettier skip the generated file (Decision 15); `tsc` still checks it.
  - `openapi-typescript` 7.13 asks for TypeScript 5. An override in `package.json` lets it use the project's TypeScript 6, which it works with (Decision 16).
  - `Panel.tsx` holds `Panel`, `Facts` and `Amount`, which the claim page, the run panel and the instructions page share. `DecisionPanel.tsx`, with the sections read, the sign-off and the payment, and `FailedRuns.tsx` moved out of `ClaimPage.tsx`.
  - The Failed runs panel counts the failed runs, with `times()` in `format.ts`, rather than saying "twice". With today's limit of two, the text is the same.
  - Smaller fixes: the run panel uses its `running` value, the instructions page's `Document` is `InstructionsDocument`, and the refresh intervals are `QUEUE_REFRESH_MS` and `CLAIM_REFRESH_MS`. `claimPageQueries.tsx`, a test helper, is now `ClaimPage.testUtils.tsx`.
  - `e2e/helpers.ts` holds the brand's colors (`BRAND`), the queue's refresh wait (`QUEUE_REFRESH`) and one `send()` for the requests the tests make in the agent's place.
  - `dashboard/src/layers.test.ts` checks the dashboard's layers, as `tests/test_layers.py` checks the backend's and the agent's.
- **Phase 6, filters and pages on the queue.** The queue page can show one state's claims, and a page of them at a time:
  - **The counts are filters.** Each of the five counts is a button. Choosing one shows only that state's claims and rings the count in the ink color. Choosing it again, or "Show all claims" on the line above the list, shows every claim. The line says which filter is on, as in "Waiting: 20 claims", or "No claims are in progress." when none match. The counts go on counting every claim.
  - **Pages of 10, 25 or 50.** A paging bar below the list has a Show selector, the claims shown, as in "Showing 11–20 of 25", and Prev and Next. It sticks to the bottom of the screen while any of the list is on it, and on a phone it takes two lines. Changing the filter or the page size goes back to the first page, and Next or Prev brings the top of the list into view. Prev on the first page and Next on the last are marked unavailable with `aria-disabled`, so a press that reaches either end keeps the keyboard's focus on the button (Decision 17).
  - **The view is in the address,** as in `#/?state=waiting&show=10&page=2`, so a reload, a bookmark or the browser's Back button shows the same claims. A value that makes no sense falls back to the default: every claim, 25 to a page, the first page. A claim's "Back to the queue" returns to the view it was opened from, and the header's Queue link opens the default view.
  - **The dashboard does the filtering and paging,** from the claims it already fetches every 5 seconds; the API is unchanged (Decision 9). A refresh keeps the filter, and if the list shrinks below the page shown, it shows the last page.
  - With the default view, the queue looks as it did before the phase, apart from the paging bar below the list: with the bar hidden, screenshots at 1400px and 360px in light and dark mode match those from before pixel for pixel.
  - `dashboard/src/queueView.ts` reads the view from the address, writes it back and picks out the page shown, below `Queue.tsx` in the dashboard's layers. `e2e/queue.spec.ts` checks the paging bar stays on screen at 360, 768 and 1024px, and that the view survives a reload and a visit to a claim.
- **Phase 7, the conventions and handover.** `docs/CODE_STANDARDS.md` has a "Code organization" section with the conventions this plan set, so later builds keep to them: one home for each name and value, typed models across the API, thin routes, imports one way, one module one job, no work on import, and shared components and test helpers in files of their own. `docs/SPEC.md` asks for the queue's filters and pages. Live, on a freshly seeded scratch database on 2026-12-07:
  - `uv run -m agent --cap 1` worked CLM-1001 through the queue agent in 22 seconds, approved and paid at $420.00, and exited with status 0. The run panel showed its one item done and its summary.
  - `uv run -m agent CLM-1008` worked one named claim in 19 seconds: approved at $2,240.00, waiting for sign-off, as in both of the harness's live runs.
  - Both claim pages showed their decision, sections read and steps as before, through to the closing note.

  One fix came out of the run: the command line opened with "up to 1 claims". `claim_count()` in `agent/report.py` now writes "1 claim" or "N claims" for the command line and for the queue agent's cap refusal, which had its own copy of the rule.

## The harness

- **Phase 1, failed runs, documents and runs in the backend.** A run that ends without a decision is recorded as a failed run, with its thread ID and reason, and `release_claim` now takes both. A claim's first failed run puts it back in `waiting`. Its second leaves it in a fifth state, `left_for_handler`, which the agent can't start again. `get_claim` lists a claim's failed runs. The dashboard shows Left for a handler as a Raspberry badge with its own count. The five counts sit in one row at full width, three to a row below 1200px and two below 1000px. The backend now splits the policy wording and the claims manual into their numbered sections. It can list them, read one, and search both for a word or phrase, returning each match's lines cut at word boundaries. It also keeps runs of the queue agent (`backend/runs.py`), each with a cap, a to-do list replaced whole on each write, and a summary when it ends. Every new operation logs its key steps with the request ID. The new tables are created when the backend starts, so the dev database needs no reset.
- **Phase 2, the claim agent looks things up.** The agent no longer gets the policy wording whole: it looks up the sections it needs in the wording and the claims manual. Its instructions are `backend/instructions/claim.md`, written from the wording and the manual, which replaces `backend/instructions.md`; `GET /api/instructions` still returns them as `{"text": …}`. It has eight tools, each a thin wrapper around one API operation: `get_claim`, `get_policy`, `get_claim_history`, `list_sections`, `read_section`, `search_documents`, `record_decision` and `pay_claim`. `get_claim`, `record_decision` and `pay_claim` take no claim ID: they act on the run's own claim. Each section read is recorded as a Read step named for the section, such as `Claims manual 9. Repeat claims`. A decision's section may be one of the manual's. `GET /api/policy-wording` is gone. The default model is `deepseek/deepseek-v4.1-flash` with low reasoning effort and OpenRouter's `require_parameters`; a model call times out after 60 seconds. The harness retries a backend call that fails with a network error or a 5xx twice, with backoff, before the run fails, and stops a run at 30 model calls, which ends it without a decision. The command line prints where a claim stands after a failed run: back in the queue for one more try, or left for a handler.
- **Phase 3, the queue agent.** `uv run -m agent` now runs the queue agent (`agent/queue.py`) once for the whole queue, and `--cap N` caps the run at N claims. It has three tools: `list_waiting_claims`, `write_todos`, which replaces the run's to-do list in the backend, and `work_claim`, which hands one claim to a fresh claim agent and returns the claim's one-line report, built in code from its record. `work_claim` enforces the cap, counting distinct claims started, so a second try doesn't use a place; refuses a claim past the cap with "this run's cap of N claims is reached"; and turns any failure of a claim's run into its report, so the run goes on. A middleware check (`MissedClaimsCheck`) runs when the queue agent tries to finish: if a claim it started is back in the queue, or it has places left under its cap and claims are waiting, it sends the agent back to work, naming them, at most three times. The run ends with the queue agent's final reply as its summary, or with the error if the queue agent fails. Its instructions are `backend/instructions/queue.md`, and `GET /api/instructions` now returns `{"queue": …, "claim": …}`; the Instructions page shows both, under "Running the queue" and "Working a claim". `uv run -m agent CLM-1001` still works one named claim with the claim agent alone.
- **Phase 4, the run on the dashboard.** The queue page has a "Current run" panel between the counts and the claims, refreshed with the queue every 5 seconds. It shows the latest run's ID, start time and cap, a Running badge or its end time, and its to-do list, each item with its status badge: To do in Cerulean, In progress in Marigold, Done in Sea Green and Left for a handler in Raspberry. Once the run ends, its summary follows. Before the first run it says the agent hasn't run the queue yet. The list fills one column, then a second on wide screens, and on a phone each badge sits above its item. On a claim's page, the decision panel lists the sections the deciding run read, each once, or None, and a claim left for a handler gets a "Failed runs" panel listing each failed run's time, thread ID and reason. Below 1200px the queue table's cells are narrower, so its nine columns fit a 1024px screen with a claim left for a handler in the list. The e2e tests drive a run and a claim released twice through the API, and check the run panel, the sections read and the failed runs at 360, 768 and 1024px.
- **Phase 5, five claims, live, and handover.** Two live runs of `uv run -m agent --cap 5`, each on a freshly seeded database, worked the five oldest claims on their own in about 2 minutes, and the other 20 stayed waiting. Both runs gave the same decisions: CLM-1001 approved and paid at $420, CLM-1008 approved at $2,240 and CLM-1011 at $1,150, both waiting for sign-off, CLM-1018 referred for proof of value, and CLM-1010 declined. The run panel filled in and was ticked off without a reload, and each claim's page showed its Read steps, 6 to 11 of them, and its sections read. Two fixes came out of the first run:
  - The queue agent wrote its summary in Markdown, which the dashboard shows as raw text, and opened it by saying how it decided to stop. Its instructions now ask for the summary alone, in plain text.
  - `list_waiting_claims` now gives each amount already formatted, such as `$2,440.00`, so the to-do items match the rest of the page. The model had written `$2440.00`.

  `uv run -m agent CLM-1001` was also run as written on a fresh database: approved and paid in 17 seconds, with no run on the queue page.

## Built

- **Phase 1, the records and the read API.** The backend keeps UnderCover's records in SQLite, seeded from six files in `data/` (never `data/evals/`). It serves the claims queue (oldest first), each claim in full, policies with their plan limits and add-ons, customers' previous claims (with no personal details), the policy wording, the agent's instructions and the handlers. Every request is logged on entry and exit with a request ID and its duration, and every error response is logged at `ERROR` level.
- **Phase 2, claim states, decisions, payments, sign-off and payment confirmation.** A claim moves `waiting` → `in_progress` → `decided`, or through `waiting_for_signoff` when an approval is over the $1,000 payout approval limit, and a run that ends without a decision returns it to `waiting`. The backend enforces the rules: `pay_claim` pays only approvals of $1,000 or less, as the UnderCover Agent; a handler's `sign_off` approves a larger payout without paying it; and only `confirm_payment`, by a named handler, pays it. Every payment records who authorized it. Each rule logs its key operations with the request's ID.
- **Phase 3, the UnderCover Agent.** The agent works one claim at a time on the model in `MODEL_NAME`, or `openai/gpt-6-luna` with low reasoning effort by default. Its instructions are `backend/instructions.md`, served by `GET /api/instructions`. It has six tools, each a thin wrapper around one API operation: `get_claim`, `get_policy`, `get_claim_history`, `get_policy_wording`, `record_decision` and `pay_claim`. It has no tool to sign off or confirm a payment. The runner starts the claim, records every reply, tool call and tool result as a step under the run's thread ID, and returns the claim to the queue if the run ends without a decision or fails. Each backend call carries a request ID made from the thread ID, so a run's lines in the backend log can be found by it. The backend must be running for the agent to work.
- **Phase 4, the dashboard's queue and claim pages.** The queue (`#/`) shows a count for each state and every claim oldest first, with its status, decision, payout and payment (Paid or To confirm), and refreshes every 5 seconds. Each claim's page (`#/claims/CLM-1001`) shows the story, the items, the documents, the policy with the limits for the claim's type, the customer's previous claims and, once decided, the decision with its reason, policy section, sign-off and payment. Both pages follow the brand in light and dark mode and fit screens from 360px wide: below 1000px the queue shows a card per claim. The end-to-end tests run on their own backend (port 8001, database `e2e/undercover-e2e.db`, reset at start) and dashboard (port 5174), so they never touch the dev database.
- **Phase 5, live steps, sign-off and the instructions page.** Each claim's page lists the agent's steps, each with its kind, time and detail. It refreshes the claim and its steps every 2 seconds while the claim is waiting or in progress, and after that until the agent's run ends. The runner now closes every run with a note, `Run <thread_id> ended`, even when the run fails, so the page sees the payment and the closing reply that come after a decision. A claim waiting for sign-off has a handler picker and a "Sign off" button. Once it's signed off, a second picker and a "Confirm payment of $…" button appear. A payment shows who authorized it: a named handler, or the UnderCover Agent. The Instructions page (`#/instructions`) shows `backend/instructions.md` read-only, and a header links the queue and the instructions. The e2e tests cover the steps (including a payment after the decision), sign-off then payment confirmation, and the instructions, each at phone and tablet sizes too.
- **Phase 6, the whole queue, live, and handover.** The agent worked all 25 claims live. In the final run it approved 16, declined 6 and referred 3. The agent paid 14 approvals of $1,000 or less itself. The two approvals over $1,000 waited for sign-off, and handlers then signed off and paid one of them, CLM-1003; CLM-1008 is still waiting. Three fixes came out of the runs:
  - The model retries a refused call with backoff for up to about a minute, so OpenRouter's per-minute limits slow the queue down rather than stopping it.
  - The command line goes on to the next claim when one claim's run fails, and logs the traceback.
  - The instructions ask for one policy section, written as the wording's heading.
  
  The issues the runs found and that aren't fixed are listed under Known issues below.

## Known issues

Found in Phase 6's whole-queue runs on 2026-12-04, and checked against the policy wording and the claim records, not against the answer key in `data/evals/`.

Rechecked in the harness's two capped runs on 2026-12-06, which worked CLM-1001, CLM-1008, CLM-1010, CLM-1011 and CLM-1018. Both runs gave the same five decisions. CLM-1008 and CLM-1011, both wrong in the pilot, came out right both times, checked by hand against the wording and the manual: $2,240 once the airline's $200 credit is taken off, and $1,150, which needs sign-off. CLM-1004 and CLM-1025 weren't among the five. Two clean runs on five claims don't show these issues are fixed, and the model still works out the payout, so they stay listed.

- **Decisions vary between runs.** Two runs of the whole queue on the same records and wording gave different decisions on 4 of 25 claims: CLM-1004, CLM-1008, CLM-1011 and CLM-1025. One clean run can't show that a change fixes this. That needs repeated, scored runs, which the pilot leaves for later.
- **The agent can add up wrong.** On CLM-1011 it listed eligible amounts that come to $1,510 but wrote $1,210, so it paid $810 with no handler sign-off. Under the wording the payout is $1,150, which needs sign-off. On CLM-1008 it wrote that it took the airline's $200 credit off, then approved the full $2,440. The backend enforces the $1,000 limit on the payout the agent records, so it can't catch a payout that was worked out wrong. Working the payout out in code, not in the model, would.
- **The agent can credit a fact to the wrong source.** On CLM-1025 it wrote that the carrier confirmed the cause of the delay. The carrier's certificate gives only the times, and the cause comes from the customer's story. Section 3 asks for the carrier's confirmation of the cause, so the claim should have been referred.
- **Judgment calls aren't always referred.** On CLM-1004 the agent left out a dress bought while the bag was delayed, as "not established as essential". The instructions say to refer a claim that needs a person's judgment.

Until these are fixed, a handler signing off a claim should check the working in the agent's reason, where the CLM-1008 slip shows.

Two more, about the harness and the dashboard rather than the decisions:

- **The sign-off and payment button drops the keyboard's focus.** Found in Cleanup Phase 6. The button is `disabled` while its request runs, and a disabled button loses the focus, so for a moment nothing has a focus ring and a screen reader loses its place. On success the form is replaced anyway; after a failure the button comes back, but the focus doesn't. The queue's Prev and Next had the same fault, fixed with `aria-disabled` (`docs/PLAN_CLEANUP.md`, Decision 17).
- **A killed agent leaves its claim in progress.** If the agent's process is killed mid-claim, or the backend is down when the run tries to release the claim, the claim stays `in_progress` and the run stays "Running" on the queue page. Nothing releases it, and the agent can't start it again. In development, `uv run -m backend.reset` is the only way out. A Ctrl-C isn't a kill: the run releases its claim as a failed run, with "The run was stopped by KeyboardInterrupt" as the reason. Durable state, on Week 2 Day 3, is where this gets fixed.

## How to run it

| Command | What it does |
|---|---|
| `npm run dev` | Starts the backend on port 8000 and the dashboard on port 5173 |
| `uv run -m backend.reset` | Deletes the database and seeds it again from `data/` |
| `npm run api:types` | Writes the API's OpenAPI schema to `backend/openapi.json`, then the dashboard's API types to `dashboard/src/schema.ts` from it. Run it after changing an operation or a model; the checks fail while either file is out of date |
| `uv run -m backend.openapi` | Writes `backend/openapi.json` alone, the first half of `npm run api:types` |
| `uv run -m agent` | Runs the queue agent on every waiting claim. It prints the run's ID, each claim's outcome on one line as it comes back, then the run's summary, and any claims it missed. A claim whose run fails gets a line saying why, and whether it's back in the queue or left for a handler, and the run goes on. The exit status is 1 if any claim the run started ended undecided, or any was missed. If no claims are waiting, it says so and exits without starting a run. Needs the backend running and `OPENROUTER_API_KEY` in `.env` |
| `uv run -m agent --cap 5` | The same, with the run capped at five claims. The other claims stay waiting |
| `uv run -m agent CLM-1001` | Works one named claim with the claim agent alone: no queue agent, no to-do list. Exits with status 1 if the claim isn't waiting or isn't decided |
| `npm run check` | Runs every check: Python, TypeScript and end-to-end |
| `npm run e2e` | Runs the Playwright tests on their own servers: the backend on port 8001 with `e2e/undercover-e2e.db`, reset at start, and the dashboard on port 5174 |

The database is `backend/undercover.db`, created and seeded the first time the backend starts. Set `UNDERCOVER_DB` to use another file. The dashboard's `/api` proxy and the agent both send requests to `UNDERCOVER_API_URL`, `http://127.0.0.1:8000` by default; for the agent, it can go in `.env`.

## The API

Every operation answers with a response model from `backend/schemas.py`, and every field of every model is always present, `null` where it has no value. The full schema is `backend/openapi.json`, and `/docs` on the running backend.

| Method and path | `operation_id` |
|---|---|
| `GET /api/health` | `health` |
| `GET /api/claims` | `list_claims` |
| `GET /api/claims/{claim_id}` | `get_claim` |
| `GET /api/policies/{policy_id}` | `get_policy` |
| `GET /api/customers/{customer_id}/history` | `get_claim_history` |
| `GET /api/instructions` | `get_instructions`: `{"queue": …, "claim": …}` |
| `GET /api/handlers` | `list_handlers` |
| `GET /api/documents/{document}/sections` | `list_sections` |
| `GET /api/documents/{document}/sections/{section}` | `read_section` |
| `GET /api/documents/search?query=…` | `search_documents` |
| `POST /api/runs` | `start_run` |
| `PUT /api/runs/{run_id}/todos` | `write_todos` |
| `POST /api/runs/{run_id}/end` | `end_run` |
| `GET /api/runs/current` | `get_current_run` |
| `POST /api/claims/{claim_id}/start` | `start_claim` |
| `POST /api/claims/{claim_id}/release` | `release_claim`: records a failed run, with its thread ID and reason |
| `POST /api/claims/{claim_id}/steps` | `record_step` |
| `GET /api/claims/{claim_id}/steps` | `list_steps` |
| `POST /api/claims/{claim_id}/decision` | `record_decision` |
| `POST /api/claims/{claim_id}/payments` | `pay_claim` |
| `POST /api/claims/{claim_id}/sign-off` | `sign_off` |
| `POST /api/claims/{claim_id}/confirm-payment` | `confirm_payment` |
