# Plan: the review fixes, code cleanup, and queue filters and pages

This plan acts on two code reviews of the harness build, both on 2026-12-07. It also adds two features to the queue page, requested the same day:
- the state counts at the top become filters;
- the list shows 10, 25 or 50 claims at a time, with Next and Prev.

- **The first review looked for bugs.** It found a serious one: the cap on a run doesn't hold when the queue agent asks for several claims in one turn. It also found three smaller ones.
- **The second review looked at how the code is organized:** where code lives, what is written twice, and which values have no single home. The harness plan said what to build but not how to organize it, and the code drifted:
  - `agent/main.py` became a grab-bag.
  - The same logic is written two or three times.
  - The claim states and other names are copied across the backend, the agent and the dashboard, with nothing to keep the copies in step.

There's no brief in `labs/` for this work: the two reviews are the brief, and "Where each finding goes" below lists every finding. The plan includes everything both reviews raised, with one exception, withdrawn as explained under "Not in this plan". That includes Pydantic response models for every API operation, and dashboard types generated from them.

Week 2 Day 3 reworks some of this code again, moving the records to Supabase and the claim agent to a LangGraph graph. Doing the cleanup first gives that build a typed API contract and one place for each name to start from.

There are seven phases:

- Phase 1 fixes the bugs.
- Phases 2 to 5 reorganize the code without changing what it does. The API returns the same JSON, the command line prints the same lines and the dashboard looks the same. The only exceptions are three pieces of text that stop hard-coding "twice", noted in Phases 4 and 5.
- Phase 6 adds the queue's filters and pages, on the reorganized dashboard.
- Phase 7 records the conventions, checks everything and hands over.

Each phase ends with its tests, a passing pre-commit hook, its criteria ticked here, an update to `docs/STATUS.md`, an update to `docs/ARCHITECTURE.md` wherever the phase moves a component, and a commit. `docs/PLAN.md` and `docs/PLAN_HARNESS.md` are finished plans and stay as they are.

## Design decisions

These choices shape the work and are worth reviewing before it starts.

### Fix the bugs first, then reorganize

The bug fixes change behavior, and each comes with a test that fails before its fix. Fixing them first puts those tests in place to guard the refactors that follow, so a refactor never has to carry a behavior change inside it.

### A refactor changes nothing a user can see

Phases 2 to 5 are each checked against what the product did before that phase:

- **The API:** `openapi.json` is saved before Phase 2, and Phase 2 must leave it the same JSON, with only the order of the paths free to change as the routes move into routers. Phase 3 adds response schemas. From then on, the operations, their parameters and their request bodies must stay the same, and a fixed set of calls must return the same JSON as before.
- **The command line:** the command line's tests expect the same output as before, except for the report and the release note on a claim left for a handler (Phase 4).
- **The dashboard:** the e2e tests pass unchanged. Screenshots of the queue page and two claim pages, at 1400px and 360px in light and dark mode, match copies taken before Phase 5. The only exception is the first sentence of the Failed runs panel.

### One home for each name

The claim states, to-do states, step kinds, decision kinds and document names are each written in several places today. After this plan:

- **The backend defines each set once,** as a `Literal` type in `backend/schemas.py`. The rule modules' constants, such as `WAITING`, are typed with them, so pyright catches a misspelling.
- **The dashboard gets them from the backend.** Its API types are generated from the backend's OpenAPI schema (Phase 5), so a change in the backend reaches the dashboard's type check.
- **The agent keeps its own copies, in one module, `agent/api.py`.** `docs/TECH_STACK.md` says the agent reaches the backend only through its API, so its code can't import the backend's. A test compares each copy with the backend's. The test may import the backend; the agent's code may not. Where an architecture rule forces a copy, a test keeps the copies in step.

Values follow the same rule. A number or a piece of text used in more than one place gets a name in the module that owns it. Examples are the backend client's timeout, the text of a failed run and the closing note.

### Response models and generated types

**The problem.** Every route returns `dict[str, Any]` today. The shape of a claim is written three times:
- in the code that turns SQL rows into dicts in `backend/claims.py`;
- in the `Claim` interface in `dashboard/src/api.ts`;
- in the keys the agent reads.

Nothing checks that the three agree, and the API's documentation has no response schemas.

**After Phase 3:**
- Every operation declares a Pydantic response model in `backend/schemas.py`.
- The functions that read and change records return those models rather than dicts, so pyright checks the shapes all the way from the SQL to the route.
- FastAPI checks every response against its model and publishes the schemas in `openapi.json`.
- Every field of a response model is required, with `None` where the value can be null, such as a claim's decision before it's decided. That matches the API today, where every key is always present, with one exception that Phase 3 found: an add-on's electronics limit (Decision 14).

**The committed schema.** `uv run -m backend.openapi` writes the schema to `backend/openapi.json`, which is committed. A test fails if the committed file differs from the app's schema, and names the command that fixes it.

**Phase 5's generated types.**
- `openapi-typescript` turns `backend/openapi.json` into `dashboard/src/schema.ts`, also committed, and `api.ts` takes its types from it.
- `npm run api:types` runs both steps, and `npm run check:ts` fails if `schema.ts` is out of date.
- A change to a response model that isn't carried through to the dashboard therefore fails the checks, rather than breaking in the browser.

**Docstrings** stay as `docs/TECH_STACK.md` requires: one line on each route and on each Pydantic model, because FastAPI publishes them in the API's documentation.

### The backend's layout

`backend/main.py` is 535 lines today. It holds the request models, the logging middleware and the error handlers, plus the routes for claims, policies, customers, handlers, documents, instructions and runs. Some of those routes contain their SQL. After Phase 2:

| Module | Holds |
|---|---|
| `backend/main.py` | The app, its startup, the logging middleware, the error handlers and the health check |
| `backend/routes/claims.py`, `records.py`, `documents.py` and `runs.py` | Each area's routes, as an `APIRouter`. `routes/__init__.py` holds the database dependency they share. The instructions route sits with the documents |
| `backend/schemas.py` | The request models, the `Literal` names, and from Phase 3 the response models |
| `backend/errors.py` | `RuleError`, the one exception for a request the rules refuse. It replaces `ClaimError`, which `backend/runs.py` borrows for runs today |
| `backend/records.py` | Reading policies, customers' claim history and the handlers: the SQL that's in the routes today |
| `backend/claims.py`, `runs.py` and `documents.py` | As now, raising `RuleError`. `documents.py` also names the instruction files |
| `backend/db.py` | As now, plus `now()`, which replaces the copies in `claims.py` and `runs.py` |
| `backend/logs.py` | The request ID, now added to every log record automatically, so no log call passes it by hand |

### The agent's layout

After Phase 4:

| Module | Holds |
|---|---|
| `agent/api.py` | The backend client and the agent's view of the backend: <ul><li>the backend's URL, from `UNDERCOVER_API_URL` like the dashboard's proxy, defaulting to `http://127.0.0.1:8000`</li><li>`BACKEND_TIMEOUT`, `Api`, `segment`, `answer`, `new_id` and `waiting_claims`</li><li>the retry for failed backend calls</li><li>the agent's copies of the backend's names</li><li>a `Claim` `TypedDict` for the fields the agent reads</li></ul> |
| `agent/llm.py` | `model()` and its settings |
| `agent/report.py` | The text the agents and the command line show: a claim's one-line report, the release note, the closing note and the text of a failed run |
| `agent/main.py` | The claim agent, as `docs/TECH_STACK.md` describes it: its tools, its middleware, `steps_of`, `run()`, and `work_one()`, which works one claim and turns any outcome into its report |
| `agent/queue.py` | The queue agent, using `work_one()` |
| `agent/__main__.py` | The command line, also using `work_one()`. It loads `.env`, which `agent/main.py` does on import today |

`work_one()` removes the duplication between `QueueRun.work` and the command line's `work_claims`. Today both do the same four things:
- make a thread ID and call `run()`;
- turn a claim that can't be worked into "not worked";
- log any other failure;
- then report the claim.

### The dashboard's layout

After Phase 5:

- **`dashboard/src/schema.ts`** is generated. `api.ts` keeps the fetch functions and `ApiError`, and names the generated types it uses, such as `type Claim = Schemas["Claim"]`.
- **`Panel.tsx`** holds `Panel`, `Facts` and `Amount`. Today `Panel` is private to `ClaimPage.tsx`, and `RunPanel.tsx` and `InstructionsPage.tsx` each copy its markup.
- **`DecisionPanel.tsx` and `FailedRuns.tsx`** move out of `ClaimPage.tsx`. The decision panel takes the sections read, the sign-off and the payment with it. `ClaimPage.tsx` keeps loading and refreshing the claim, and its other panels.
- **`ClaimPage.testUtils.tsx`** is the new name of `claimPageQueries.tsx`, a test helper whose name doesn't say so.
- **`e2e/helpers.ts`** holds the brand colors and the queue's refresh wait, which two specs define separately today.

### Filters and pages on the queue

The queue page shows every claim in one list today. That works for 25 claims, but not for a queue that grows. Phase 6 adds the two features as follows.

**The counts become filters.**
- Each of the five state counts at the top becomes a button. Choosing one shows only the claims in that state; choosing it again shows every claim.
- One state is shown at a time (Decision 10).
- The chosen count is marked with a ring around the whole count, in the ink color: Midnight in light mode, Sea Mist in dark. The brand rules out borders on one edge.
- The counts go on counting every claim, whatever the filter, so they still show the whole queue at a glance.
- While a filter is on, a line above the list says which, such as "Waiting: 20 claims", with a "Show all claims" button.
- A filter that matches no claims says so, such as "No claims are in progress."

**Pages of 10, 25 or 50.**
- A paging bar below the list holds:
  - a "Show" selector with 10, 25 and 50 per page;
  - the claims shown, such as "Showing 11–20 of 25";
  - Prev and Next buttons, each marked unavailable with `aria-disabled` when there's no page that way (Decision 17).
- The default is 25 (Decision 11), so today's 25 claims still fit on one page and the queue looks as it does now until someone changes it.
- Changing the filter or the page size goes back to the first page.
- Next and Prev bring the top of the list into view.

**The controls never scroll off.** `docs/BRAND.md` asks for page controls that are always visible, never scrolled off the screen. The paging bar sticks to the bottom of the screen whenever any of the list is on screen, at every width from 360px (Decision 13). On a phone, its parts wrap onto two lines.

**The dashboard filters and pages, not the API** (Decision 9).
- The queue page already fetches every claim every 5 seconds, and the counts need every claim anyway.
- Paging in the API would need optional inputs (a state, a page and a size), which `docs/TECH_STACK.md` rules out.
- Each refresh applies the filter and the page to the latest claims, so a claim that changes state joins or leaves a filtered list on the next refresh.
- If the list shrinks so the page shown no longer exists, the page moves back to the last one.

**The view is in the address** (Decision 12).
- The filter, page size and page appear in the address, as in `#/?state=waiting&show=10&page=2`. A reload, a bookmark or a shared link opens the same view, and the browser's Back button steps back through the views.
- A value that makes no sense, such as `show=7`, falls back to the default: every claim, 25 per page, the first page.
- Changing the view doesn't jump to the top of the page, as changing pages does today.
- The claim page's "Back to the queue" returns to the view you left. The header's Queue link opens the default view.

### Imports go one way

A check of the code on 2026-12-07 found no cycles:
- **No mutual imports.** No module imports another that imports it back, in the backend, the agent or the dashboard.
- **One-way calls between processes.** The agent and the dashboard call the backend, and the backend calls neither: it imports no HTTP client. The dashboard learns what the agent is doing by polling.
- **Three callbacks, all one-way.** Three places hand a function down for a lower module to call: `on_report` and `claim_llm` in the queue, and `onDone` in `HandlerActions`. None of the lower modules imports its caller, so the imports still go one way.

Nothing keeps it that way, so this plan sets the layers and checks them. A module imports only from layers below its own, never from its own layer or one above. That also rules out cycles.

**Backend,** top to bottom:
1. `openapi`
2. `main`, `reset`
3. `routes.claims`, `routes.records`, `routes.documents`, `routes.runs`
4. `routes`: the package's shared database dependency
5. `claims`, `runs`, `records`, `documents`
6. `schemas`, `errors`, `db`, `logs`

**Agent,** top to bottom:
1. `__main__`
2. `queue`
3. `main`
4. `report`
5. `api`, `llm`

**Dashboard,** top to bottom:
1. `main`
2. `App`
3. `Queue`, `ClaimPage`, `InstructionsPage`
4. `DecisionPanel`, `FailedRuns`, `RunPanel`, `Steps`
5. `HandlerActions`, which the decision panel shows
6. `Panel`, `badges`
7. `queueView`, which reads the list of states from `format`
8. `format`
9. `api`
10. `schema`, generated

**The check.** Two tests, one per language, build the import graph from the code itself and fail if:
- a module imports from its own layer or a higher one;
- a module has no layer. A new module has to be given a place before the tests pass. Only an empty package `__init__.py`, such as `agent/__init__.py`, needs none.

The Python test, `tests/test_layers.py`, reads the imports with Python's `ast` module. It lives in a new top-level `tests/` folder, added to pytest's `testpaths`, because the rule covers both packages. The dashboard's test, `dashboard/src/layers.test.ts`, reads the imports with TypeScript's own parser (`ts.preProcessFile`). Both cover type-only imports, and leave out tests and test helpers. Neither adds a dependency.

The plan's own steps follow the layers in two places where a careless step would break them:
- **Phase 3:** `schemas.py` is in the bottom layer and imports nothing from the backend. The record modules start importing it in Phase 3, so a response model that borrowed a constant from `claims.py` would make the two import each other.
- **Phase 6:** `App` gives the last queue view to `ClaimPage` as a prop. `ClaimPage` never imports it from `App`, which imports `ClaimPage`.

### Testing

Each bug fix gets a test that fails before the fix. The reorganization moves tests with the code they test, and adds five:
- a comparison of the agent's names with the backend's;
- a check that `backend/openapi.json` is current;
- a check that `schema.ts` is current;
- the two layer checks above.

The command line's tests move to `agent/tests/test_cli.py`; today they're split between `test_agent.py` and `test_queue.py`. Builders used by more than one test file, such as a decision to record, move to `agent/tests/stubs.py`. The number of seeded claims becomes a named constant there.

## Conventions this plan sets

Phase 7 adds these to `docs/CODE_STANDARDS.md`, so that later builds follow them (Decision 7).

- **One home for each name and value.** A name or value used in more than one module is defined once, in the module that owns it. Numbers and text get names, such as a timeout, a limit or the length of an ID.
- **Copies across the API are checked, not shared.** The agent reaches the backend only through its API. Where it needs the backend's names, it keeps one copy in `agent/api.py`, and a test compares that copy with the backend's.
- **Every API operation has a response model.** No `dict[str, Any]` crosses the API. The dashboard's types are generated from the OpenAPI schema, never written by hand.
- **Routes are thin.** Each area's routes sit in `backend/routes/`. SQL sits in the modules that own the records, never in a route.
- **Imports go one way.** Each package's modules sit in layers, and a module imports only from the layers below its own. A test in each language enforces the layers, and a new module is given a layer when it's added.
- **One module, one job.** An agent's module holds that agent. Code that both agents use sits in a module of its own, such as `api.py`, `llm.py` or `report.py`, never in one agent's module for the other to import.
- **No work on import.** Importing a module defines things and does nothing else. Loading `.env` and setting up logging are the entry point's job.
- **Shared components and test helpers have their own files.** A component used on more than one page has its own file. A test helper's file name says what it is (`*.testUtils.tsx`). Values shared by e2e specs sit in `e2e/helpers.ts`.

The docstring and brace rules stay as they are.

## Where each finding goes

| Finding | Phase |
|---|---|
| The cap doesn't hold when the queue agent asks for several claims in one turn | 1 |
| Ctrl-C records the reason "The run ended without a decision" | 1 |
| A claim page can stop refreshing before the run's closing note | 1 |
| `start_run` checks and inserts in two statements | 1 |
| A killed agent process leaves its claim `in_progress` | 1, listed under Known issues. The fix is Week 2 Day 3's |
| The route docstrings aren't NumPy style | Withdrawn: see "Not in this plan" |
| The backend's own structure: <ul><li>`ClaimError` is used for runs</li><li>`_now()` is written twice</li><li>the request ID is passed by hand</li><li>`backend/main.py` holds everything</li><li>some routes contain SQL</li></ul> | 2 |
| No response models, and the shapes are written three times | 3, then 5 |
| The claim states and other names are copied, with nothing to keep them in step | 2 for the backend's home, 4 for the agent's copies and their test, 5 for the dashboard's generated types |
| The agent's structure: <ul><li>`agent/main.py` is a grab-bag</li><li>working one claim is written twice</li><li>listing the waiting claims is written three times</li><li>messages and IDs are rebuilt by hand</li><li>"twice" is hard-coded</li></ul> | 4 (5 for the dashboard's "twice") |
| The agent's smaller issues: <ul><li>`QueueRun` takes the run ID twice</li><li>`Api.thread_id` is misnamed</li><li>the middleware is built two ways</li><li>three modules share one logger name</li><li>the backend client's timeout has no name</li><li>claims are untyped dicts</li><li>`report()` is read by both the command line and the model</li></ul> | 4 |
| `load_dotenv` runs on import, and the backend's URL is hard-coded | 4 |
| Test setup is repeated, the command line's tests are in two files, and the seed counts are bare numbers | 4 for Python, 5 for e2e |
| The dashboard's structure: <ul><li>`Panel` is written three times</li><li>`ClaimPage.tsx` is too big</li><li>`RunPanel` sets `running` but doesn't use it</li><li>`Document` shadows the DOM's type</li><li>a test helper's name doesn't say what it is</li></ul> | 5 |
| The brand colors and the refresh wait are defined twice in e2e, and `post` and `put` differ only by method | 5 |
| Requested: the state counts filter the queue | 6 |
| Requested: 10, 25 or 50 claims per page, with Next and Prev | 6 |
| Requested: imports go one way, and stay that way | 2 for the backend's layers and the Python check; 3 and 6 for the two steps that could break them; 4 for the agent's layers; 5 for the dashboard's check |

## The API

No operation is added, removed or renamed, and no request changes. Phase 3 gives every operation a response model, so `openapi.json` gains a schema for every response. The response bodies stay as they are. The queue's filters and pages work in the dashboard (Decision 9), so they add nothing to the API.

## Phase 1: the bugs

**Builds** the four fixes from the first review, and lists the fifth problem under Known issues.

- **`agent/queue.py`: claims run one at a time.** `QueueRun.work` holds a lock while it works a claim, so the queue agent's claims run one at a time, even when it asks for several in one turn. The cap check then sees every claim started before it (Decision 1). For a cap of one, the refusal reads "this run's cap of 1 claim is reached".
- **`agent/main.py` and `agent/queue.py`: interruptions are named.** A failed run's reason, and a queue run's summary, now name what stopped the run even when it isn't an `Exception`, as with Ctrl-C. The claim is still released, the run still ends, and the interruption still stops the program (Decision 3).
- **`dashboard/src/ClaimPage.tsx`: refresh until the closing note.** A claim page keeps refreshing until it sees its run's closing note, `Run <thread_id> ended`, matched exactly using the step's own thread ID (Decision 2). Today it stops at any note, so it can stop at the release note just before the closing note.
- **`backend/runs.py`: one statement to start a run.** `start_run` inserts with `ON CONFLICT DO NOTHING`, and returns 409 when no row was inserted. The check and the insert become one statement, as in `move()`.
- **`docs/STATUS.md`: a new Known issue.** A claim stays `in_progress`, and its run stays "Running", in two cases:
  - the agent's process is killed mid-claim;
  - the backend is down when the run tries to release the claim.

  In development, `uv run -m backend.reset` is the only way out.

Success criteria:

- [x] pytest: a stub queue model asks for three claims in one message, with a cap of 1. Exactly one claim is worked:
  - the other two are refused with "this run's cap of 1 claim is reached";
  - 24 claims are still waiting;
  - `outcome.started` lists one claim.

  The test fails on the code before the fix. (Checked in a scratch worktree of the commit before Phase 1, with the new tests copied in: all four new agent tests and the new vitest test failed there.)
- [x] pytest: with a cap of 3, the same message works all three claims, one at a time. Each claim's `queue.claim.start` log line comes after the previous claim's `queue.claim.end`
- [x] pytest: a claim run interrupted by `KeyboardInterrupt`:
  - is released with a failed run whose reason names the interruption;
  - ends with its closing note;
  - still raises `KeyboardInterrupt`.

  A queue run interrupted the same way ends with a summary that names the interruption.
- [x] vitest: a claim page whose latest step is the release note of a claim left for a handler keeps refreshing, then stops once the closing note arrives. That test fails on the code before the fix. A decided claim whose latest step is its closing note doesn't refresh
- [x] pytest: a second `start_run` with the same ID still returns 409, and `backend/runs.py` makes no separate check before the insert
- [x] `docs/STATUS.md` lists the killed process under Known issues
- [x] `npm run check` passes. (125 Python tests at 99.32% coverage, 91 vitest tests and 17 e2e tests.)

## Phase 2: the backend's layout

**Builds** the backend's layout above, with no change to what the API does. `openapi.json` is saved to the session scratchpad before the phase starts.

- `backend/errors.py`, `backend/schemas.py`, `backend/records.py` and `backend/routes/`, as in the table above
- `backend/schemas.py` also gets the `Literal` names: `ClaimStatus`, `DecisionKind`, `PaymentState`, `StepKind`, `TodoStatus` and `DocumentName`. `StepIn`, `TodoIn` and `DecisionIn` use them, and the constants in `backend/claims.py` are typed with them
- `backend/db.py`: `now()`
- `backend/logs.py`: a log record factory adds the request ID to every log record, and the log format prints it. The `request_id=%s` argument goes from every log call, and the tests check the record's `request_id` instead
- `docs/ARCHITECTURE.md`: the routes box names `backend/routes/`, and `backend/records.py` gets a box of its own
- **`tests/test_layers.py`,** with `tests` added to pytest's `testpaths`. It checks the backend's layers and the agent's present ones (`__main__`, then `queue`, then `main`) until Phase 4 changes them

Success criteria:

- [x] `openapi.json` is the same JSON as the copy saved before the phase. (This was "byte for byte" until the phase was built. Parsed, the two are equal, but two paths swapped places: `/api/handlers` now comes before `/api/instructions`. A router's routes are listed together, and the plan puts the instructions route with the documents, after the records. `/docs` lists the two operations in the new order; nothing else changed.)
- [x] pytest: `tests/test_layers.py` passes. It fails on an import from a module's own layer, on one from a higher layer, and on a module with no layer. (Each is a test of its own on a small made-up graph. Each was also planted in a scratch copy of the backend, where the check reported all three; the repo itself wasn't changed.)
- [x] `backend/runs.py` no longer imports `backend/claims.py`, which it did only for `ClaimError`
- [x] `backend/main.py` holds only the app, its startup, the middleware, the error handlers and the health check. No route runs SQL: `grep -rn "execute" backend/routes` finds nothing
- [x] `grep -rn "ClaimError\|def _now" backend` finds nothing, and `grep -rn "request_id.get()" backend` finds only `backend/logs.py`
- [x] pytest: every existing backend test passes. The only changes are to imports, and to checking `record.request_id` rather than the message text. (One more of the same kind: the test of an unhandled error patches `connect` where the database dependency now lives, `backend.routes`. One test was added, that `DOCUMENTS` and `DocumentName` list the same documents.)
- [x] The backend's log for a decision shows the same lines as before, each with its request ID. This is checked on a backend running on a scratch database. (The tests caught a bug on the way: FastAPI 0.141 keeps an included router's routes out of `app.routes`, so the middleware logged each operation by its path. It now searches the routers' own routes too, and the log on the scratch backend names each operation, from every router.)
- [x] pyright passes, including on the constants typed with the `Literal` names
- [x] `docs/ARCHITECTURE.md` matches the code
- [x] `npm run check` passes. (132 Python tests at 99.38% coverage, 91 vitest tests and 17 e2e tests.)

## Phase 3: response models

**Builds** a response model for every operation, and the committed schema.

- **`backend/schemas.py`: the response models,** each with a one-line docstring. Every field is required, with `None` where the value can be null.
  - `ClaimSummary`, and `Claim` with its parts: `Item`, `ClaimDocument`, `Decision`, `SignOff`, `Payment` and `FailedRun`.
  - `Step`.
  - `Policy` with its plan limits and add-ons, `ClaimHistory` with `PreviousClaim`, and `Handler`.
  - `Instructions`, `SectionHeading`, `Section` and `SearchMatch`.
  - `Run` with `Todo`, and `Health`.
- **The record modules return the models.** `backend/claims.py`, `runs.py`, `records.py` and `documents.py` return these models in place of dicts. `documents.Section` becomes the Pydantic model, and each route's return type is its model.
- **`backend/openapi.py`:** `uv run -m backend.openapi` writes `backend/openapi.json`.
- **A schema test** fails when `backend/openapi.json` differs from the app's schema, and names the command that fixes it.
- **`backend/schemas.py` imports nothing from the backend,** although every record module now imports it. It's in the bottom layer, so the layer test fails if it does.

Success criteria:

- [x] `curl localhost:8000/openapi.json` shows that:
  - every operation's 200 response is a named schema, a list of one, or for `get_current_run`, a named schema or null;
  - every field of every response schema is required;
  - no parameter or body field is optional.

  (Checked on the dev server: all 22 operations. The served schema equals the committed `backend/openapi.json`. Two tests in `backend/tests/test_openapi.py` now check the first two points on every run.)
- [x] The operations, their parameters and their request bodies are the same as in the copy saved before Phase 2. (So are the ten request models.)
- [x] These calls return the same JSON before and after the phase, compared as parsed JSON:
  - `list_claims`;
  - `get_claim`, for a waiting claim and for a claim decided, signed off and paid through the API;
  - `get_policy`, `get_claim_history`, `list_handlers` and `get_instructions`;
  - `list_sections`, `read_section`, `search_documents` and `list_steps`;
  - `get_current_run`, before and after a run.

  "Before" is the Phase 2 commit, in a scratch worktree. Each side runs on a freshly seeded scratch database. (153 calls, timestamps masked: every policy, every customer's history, every section of both documents, four searches, the write operations and three 404s. 151 are the same, key order included. The other two are `get_policy` for POL-2111 and POL-2115, whose add-ons now carry `"electronics_per_item_limit": null`, as Decision 14 chose.)
- [x] No function in `backend/routes/`, `backend/claims.py`, `runs.py`, `records.py` or `documents.py` is declared to return `dict[str, Any]`
- [x] pytest: `tests/test_layers.py` passes with the record modules importing `schemas.py`
- [x] pytest: the schema test passes. It fails when a response model's field is renamed without running `uv run -m backend.openapi`. (Checked in a scratch copy of the backend, renaming `SignOff.handler_name`: the test failed with "backend/openapi.json is out of date: run `uv run -m backend.openapi`". The repo wasn't changed.)
- [x] pyright and `npm run check` pass. (137 Python tests at 99.38% coverage, 93 vitest tests and 17 e2e tests.)

## Phase 4: the agent's layout

**Builds** the agent's layout above. The behavior stays the same, apart from the two messages named below.

- **The new modules:** `agent/api.py`, `agent/llm.py` and `agent/report.py`, as in the table. `agent/main.py` keeps the claim agent and gains `work_one()`.
- **One `waiting_claims(api)`,** used by the command line, by `list_waiting_claims` and by the missed-claims check.
- **The agent's names, in `agent/api.py`:** the claim states it checks, the decided states, the to-do states, the step kinds and the document names. `agent/tests/test_contract.py` compares each with the backend's `Literal`. It also checks that every key in the agent's `Claim` `TypedDict` is a field of the backend's `Claim` model.
- **One helper for each repeated piece:**
  - `new_id(prefix)` for every run ID and thread ID;
  - `failure(error)` for the text of a failed run;
  - `closing_note(thread_id)` for the closing note;
  - `usd(amount)` for money.
- **The two messages that change.** The report on a claim left for a handler, and its release note, say how many runs failed, counted from the claim's `failed_runs`. Today they say "twice", which repeats the backend's limit.
- **`QueueRun` takes the run ID once** and makes its own `Api`. `Api.thread_id` becomes `trace_id`, because a queue run's calls carry the run's ID, not a thread ID.
- **Matching names for the middleware:** `claim_middleware()` and `queue_middleware(queue)` replace `harness()` and the queue's inline list.
- **A logger per module:** `undercover.agent.claim`, `undercover.agent.queue`, `undercover.agent.api` and `undercover.agent.cli`.
- **Settings:**
  - `.env` is loaded in `main()` in `agent/__main__.py`, not on import.
  - The backend's URL comes from `UNDERCOVER_API_URL` (Decision 6).
  - The backend client's timeout is named `BACKEND_TIMEOUT`.
- **`report()`'s docstring** says who reads it:
  - the handlers, on the command line;
  - the queue agent, as `work_claim`'s result.

  It also says that `backend/instructions/queue.md` matches on its wording.
- **The tests:** `agent/tests/test_cli.py` holds the command line's tests, and `agent/tests/stubs.py` holds the shared builders.
- **`docs/ARCHITECTURE.md`:** the agent's boxes name their new modules.
- **`tests/test_layers.py`:** the agent's new layers, as in "Imports go one way".

Success criteria:

- [x] `grep` across `agent/`, tests aside, finds:
  - no claim state, to-do state or step kind written as a string outside `agent/api.py`;
  - no `uuid4` outside `new_id`;
  - one definition each of the failed-run text and the closing note.

  (The only quoted names outside `agent/api.py` are in `report()`'s and `released()`'s docstring examples. The tool descriptions and `backend/instructions/` still name the states in prose for the model, as before. The failed-run text is in `failure()` and the closing note in `closing_note()`, both in `agent/report.py`.)
- [x] `agent/queue.py` imports only `work_one` from `agent/main.py`, and neither module imports the other's helpers
- [x] pytest: `tests/test_layers.py` passes with the agent's new layers
- [x] pytest: `test_contract.py` passes. It fails when one of the agent's names is changed. (Checked in a scratch copy, renaming the to-do state `done` in `agent/api.py`: `test_the_agents_names_are_the_backends[TodoStatus]` failed. The repo wasn't changed.)
- [x] pytest: every agent test passes. The command line's tests expect the same output as before, except for the report and the release note on a claim left for a handler. (In the end those two read the same too. They now count the claim's failed runs, as "once", "twice" or "3 times", rather than writing "twice". With the backend's limit of two failed runs, that's still "twice". `agent/tests/test_report.py` checks a count of three.)
- [x] pytest: the backend client uses `UNDERCOVER_API_URL` when it's set, and importing `agent.main` doesn't read `.env`. (`test_importing_a_module_reads_no_env_file` loads a fresh copy of each agent module with `load_dotenv` replaced. Run the same way on the Phase 3 code, `agent/main.py` called `load_dotenv(override=True)` on import.)
- [x] pyright passes, with no `Any` in `_steps`, and `report()` takes the `Claim` `TypedDict`. (`_steps` takes a `ClaimAgent`, the type `create_agent` returns with no structured response.)
- [x] `docs/ARCHITECTURE.md` matches the code
- [x] `npm run check` passes. (171 Python tests at 99.50% coverage, 93 vitest tests and 17 e2e tests.)

One design choice the plan left open: where a failed claim run is caught. It's caught in `run()`, not in `work_one()`. `run()` logs the failure with its traceback, records it on the claim as before, and returns the claim. An interruption such as Ctrl-C still stops the program. Catching it in `work_one()` would have meant reading the claim again with a new `Api` for the same thread. That `Api` starts its count again, so the read's request ID would repeat the start call's. The queue's path doesn't repeat it today. This way a failed run also gets the `agent.run.end` exit log it lacked. `run(claim_id, thread_id)` keeps the signature `docs/TECH_STACK.md` describes.

## Phase 5: the dashboard on generated types

**Builds** the dashboard's layout above, and tidies the e2e tests.

- **Generated types:** `openapi-typescript` is added as a dev dependency (Decision 4).
  - `npm run api:types` runs `uv run -m backend.openapi`, then writes `dashboard/src/schema.ts`.
  - `npm run check:ts` fails if `schema.ts` doesn't match what the committed `backend/openapi.json` produces.
- **`api.ts`** takes its types from `schema.ts` and declares none of its own.
- **The new files:** `Panel.tsx`, `DecisionPanel.tsx`, `FailedRuns.tsx` and `ClaimPage.testUtils.tsx`, as described above.
- **Small fixes:**
  - `RunPanel.tsx` uses its `running` value.
  - `InstructionsPage.tsx`'s `Document` becomes `InstructionsDocument`.
  - The two refresh constants become `QUEUE_REFRESH_MS` and `CLAIM_REFRESH_MS`.
- **The Failed runs panel** says how many runs failed, counted from the claim's failed runs, rather than "twice". `ClaimRuns.test.tsx` expects the new sentence.
- **`e2e/helpers.ts`:**
  - `BRAND`, the brand colors as the browser reports them;
  - `QUEUE_REFRESH`;
  - one `send(page, method, path, data)` in place of `post` and `put`.
- **`docs/TECH_STACK.md`:** every API operation has a response model, and `openapi-typescript` generates the dashboard's API types from the OpenAPI schema.
- **`dashboard/src/layers.test.ts`:** the dashboard's layers, as in "Imports go one way". `queueView` joins them in Phase 6.

Success criteria:

- [x] `grep -n "export interface" dashboard/src/api.ts` finds nothing
- [x] vitest: `layers.test.ts` passes. It fails on an import from a module's own layer, on one from a higher layer, on a type-only import from a higher layer, and on a module with no layer (each checked, then put back). *All four were planted at once (`Panel` importing `badges`, `format` importing `Panel`, a type-only import of `Panel` in `api`, and a new `orphan.ts`), and the test named each one.*
- [x] The type check catches a renamed field, both ways (each checked, then put back). *Checked in a scratch copy of the repo, renaming `Claim.incident_location`, so the generators never wrote into the repo:*
  - renaming a field in a response model, then running `npm run api:types`, makes `tsc` fail where the dashboard uses the field; *`tsc` failed in `ClaimPage.tsx` and `testData.ts`;*
  - running `npm run check:ts` without `npm run api:types` fails on the stale `schema.ts`. *It stopped at "Generated types are not up-to-date!".*
- [x] `grep -rn "aria-labelledby" dashboard/src --include=*.tsx` finds only `Panel.tsx`, and `grep -rn "rgb(" e2e` finds only `e2e/helpers.ts`
- [x] vitest passes with coverage of 80% or more. `npm run e2e` passes, with its tests changed only in the helpers they import. *100 vitest tests at 100% of statements; 17 e2e tests.*
- [x] Playwright MCP: screenshots match those taken before the phase, at 1400px and 360px wide in light and dark mode, apart from the Failed runs panel's first sentence. The screenshots cover:
  - the queue page;
  - CLM-1001's page once decided;
  - a claim left for a handler.

  The screenshots go to `.playwright-mcp/`. *All 12 match pixel for pixel, the Failed runs sentence included: with two failed runs it still says "twice". They're in `.playwright-mcp/phase5/`, seeded on a scratch database, with the pointer moved off the page so no row shows its hover shade.*
- [x] `npm run check` passes

## Phase 6: filters and pages on the queue

**Builds** the two queue features, as described under "Filters and pages on the queue". It builds on Phase 5's layout and types. Unlike Phases 2 to 5, this phase changes what the team sees.

- **`dashboard/src/queueView.ts`:** plain functions, tested on their own, that:
  - read the view (`state`, `show` and `page`) from the address, with the defaults for values that make no sense;
  - write the view back to the address;
  - pick out the claims on the page shown.
- **`dashboard/src/Queue.tsx`:**
  - the counts as buttons that filter the list, each with `aria-pressed`;
  - the line saying which filter is on, with "Show all claims";
  - the paging bar, as a navigation landmark labeled "Pages".
- **`dashboard/src/App.tsx`:**
  - the queue's route takes the view from the address;
  - changing the view doesn't scroll to the top of the page;
  - the app remembers the last queue view shown, and gives it to `ClaimPage` as a prop for the back link.
- **`dashboard/src/ClaimPage.tsx`:** "Back to the queue" goes to that view. `ClaimPage` takes the view as a prop and never imports `App`, which imports `ClaimPage`.
- **`dashboard/src/layers.test.ts`:** `queueView` joins the layers, between `Panel` and `badges` above and `format` below.
- **`dashboard/src/styles.css`:**
  - the counts as buttons that look as they do now;
  - the chosen count's ring;
  - the paging bar stuck to the bottom of the screen, at every width from 360px.
- **`e2e/queue.spec.ts`:** the filters and the pages in a browser, at the `SCREENS` sizes.

Success criteria:

- [x] vitest: choosing the Waiting count shows only waiting claims and marks that count as pressed. The line above the list says "Waiting: N claims" and has a "Show all claims" button. Choosing the count again, or Show all claims, shows every claim. *In `QueuePages.test.tsx`, which renders the whole `App` at an address, since the view lives there.*
- [x] vitest: the counts count every claim whatever the filter, and a filter that matches no claims says so
- [x] vitest: with 25 claims and 10 per page:
  - the first page shows claims 1 to 10 and "Showing 1–10 of 25", with Prev disabled;
  - Next twice shows claims 21 to 25, with Next disabled;
  - choosing 50 shows all 25 on one page, with both buttons disabled;
  - changing the filter or the page size goes back to the first page.

  *"Disabled" is `aria-disabled` (Decision 17), and a further test checks that a press on Prev at the first page, or Next at the last, changes nothing.*
- [x] vitest: a refresh that moves claims out of the filtered state keeps the filter, and a page that no longer exists moves back to the last one
- [x] vitest (`queueView.ts`): a view written to the address reads back the same. `state=open`, `show=7`, `page=0` and `page=x` each fall back to the default. *So do `page=-1`, `page=1.5`, an empty address and `#/nowhere`; a value that makes no sense leaves the others as they are.*
- [x] vitest: the claim page's back link returns to the view last shown, and the header's Queue link opens the default view. *In `App.test.tsx`, with a claim opened by its address going back to the default view.*
- [x] vitest: `layers.test.ts` passes with `queueView` in its layer and `App` passing the view down to `ClaimPage`
- [x] e2e at 360, 768 and 1024px, with 10 per page:
  - the paging bar is on screen with the list scrolled to its top, to its middle and to its end;
  - Next and Prev change the claims shown;
  - neither the page nor any panel scrolls sideways.

  *Each test also checks that Next and Prev bring the top of the list into view; with that taken out of `Queue.tsx`, the phone's test failed, then passed once it was put back. A further test checks that Next and Prev keep the keyboard's focus at the last page and the first. The first full run caught a race in that test, a key pressed before the new page was drawn, so each press now waits for the page; the file then passed five runs over.*
- [x] e2e: a filter and a page survive a reload, and survive opening a claim and going back to the queue. *The test also checks that choosing a count doesn't move the page.*
- [x] Playwright MCP, in light and dark mode at 1400px and 360px, with screenshots in `.playwright-mcp/`:
  - the counts look as they did before the phase, apart from the chosen count's ring;
  - the paging bar follows the brand;
  - with the default view, the queue looks as it did before the phase, apart from the paging bar.

  *With the paging bar hidden, the default queue, counts included, matches Phase 5's screenshots pixel for pixel in all four. A decided claim and a claim left for a handler match too. On a phone the bar first wrapped onto three lines; it's now a grid of two. The screenshots, filtered and paged views included, are in `.playwright-mcp/phase6/`.*
- [x] Playwright MCP: the counts, the Show selector, Prev and Next can each be reached with Tab, show a visible focus ring, and work with Enter or Space. *Each shows the 2px Cerulean ring. The check found the focus dropping when Next reached the last page, which led to Decision 17; the ring on the faded Next now shows at full strength in both modes.*
- [x] `npm run check` passes, with vitest coverage of 80% or more. *171 Python tests; 131 vitest tests at 99.69% of statements, the one line left being the scroll that only a browser can run, which the e2e tests check; 22 e2e tests.*

## Phase 7: the conventions and handover

**Builds** nothing new. It records the conventions, checks the whole product and runs it live once.

- `docs/CODE_STANDARDS.md`: a short "Code organization" section with the conventions above (Decision 7)
- `docs/SPEC.md`: under "What the team needs to see", the queue can be filtered by state and shown 10, 25 or 50 claims at a time
- `docs/STATUS.md`: what this plan changed, including the queue's filters and pages, the new layout, `npm run api:types`, and Known issues as they now stand
- The live run calls a paid model, so I'll ask before it. It runs on a freshly seeded scratch database, not the dev database

Success criteria:

- [x] `docs/CODE_STANDARDS.md` lists the conventions. *Each was checked against the code first. "No `dict[str, Any]` crosses the API" wasn't quite true: the agent's client builds its request bodies as dicts. So the rule reads that every operation has a response model and every body a request model, so the backend never returns or reads an untyped `dict`, which the routes bear out.*
- [x] `docs/SPEC.md` and `docs/STATUS.md` describe the product as it now is, and every command in STATUS's table is checked as written. *Checked:*
  - *`npm run dev`, already running: the backend's health check, the dashboard and its proxy each answered;*
  - *`uv run -m backend.reset`, on a scratch file through `UNDERCOVER_DB`, so the dev database was left alone: it seeded 25 claims, 50 policies, 49 customers and 3 handlers;*
  - *`npm run api:types`, which runs `uv run -m backend.openapi`: both files came out byte-identical;*
  - *`uv run -m agent --cap N` and `uv run -m agent CLM-…`, in the live run below;*
  - *`npm run check`, which runs `npm run e2e`.*

  *`uv run -m agent` with no cap wasn't run live: it's the same run as `--cap 1` without the cap, and working all 25 claims would cost far more than the check is worth.*
- [ ] `docs/ARCHITECTURE.md` matches the finished code. You check that the mermaid diagram renders in a Markdown preview, as in the harness build. *Every file it names exists, and Phase 6 added a row for the queue's filters and pages. Control passes as before, so the diagram is unchanged. The render is yours to check.*
- [x] Live, with your OK, on a freshly seeded scratch database:
  - `uv run -m agent --cap 1` works CLM-1001 through the queue agent and exits with status 0;
  - `uv run -m agent CLM-1008` works one named claim.

  The run panel and both claim pages show the runs as before. *CLM-1001 was approved and paid at $420.00 in 22 seconds; CLM-1008 was approved at $2,240.00 and waits for sign-off. The command line's first line said "up to 1 claims", now fixed with `claim_count()` in `agent/report.py`, which the queue agent's cap refusal shares. Screenshots are in `.playwright-mcp/phase7/`.*
- [x] `npm run check` passes in full, and the dev database's hash is the same before and after. *173 Python tests, 131 vitest tests and 22 e2e tests; the dev database's SHA-256 is the same as before Phase 7.*

## Decisions confirmed

The reviews didn't settle these. The recommendations were accepted on 2026-12-07, and the plan follows them.

1. **Claims are worked one at a time.** The lock in Phase 1 runs the queue agent's claims one after another, even when it asks for several at once. That keeps three things true:
   - the cap is exact;
   - the to-do list has only one "In progress" item at a time;
   - the claims are worked in the order `backend/instructions/queue.md` describes.

   Working claims in parallel is Week 2 Day 4's brief.
2. **The closing note is matched by its text, not by a new step kind.** A new kind, such as `end`, would be cleaner. But every claim worked so far has its closing note stored as a `note`, so those claims' pages would refresh forever until the database is reset. The text `Run <thread_id> ended` has been the documented closing note since the pilot's Phase 5. So the page matches it exactly, using the step's own thread ID, and the agent builds it in one function.
3. **A Ctrl-C still counts as a failed run.** The run did end without a decision, and the release records that. A release that didn't count would need a new input to `release_claim`, and `docs/TECH_STACK.md` rules out optional inputs. What changes is the reason, which now says the run was interrupted, so a handler reading the failed runs knows why.
4. **`openapi-typescript` is added as a dev dependency.** It's the usual tool for turning an OpenAPI schema into TypeScript types, and it adds no code to the app itself.
   - The generated file is committed, so `tsc` and the dashboard's tests don't need Python to run.
   - The check catches the file going stale.
   - The alternative, keeping `api.ts` by hand, leaves the problem the review found.
5. **The record functions return Pydantic models, not dicts.** FastAPI could check dicts against a response model at the route, but pyright couldn't check the shapes before that point. With models, a misspelled key fails the type check rather than a request.
6. **The agent's backend URL comes from `UNDERCOVER_API_URL`.** That's the variable the dashboard's proxy already reads, with the same default. Today the agent's URL is fixed, so it can't be pointed at another backend, such as the e2e one on port 8001.
7. **The conventions go in `docs/CODE_STANDARDS.md`.** The harness drifted because nothing said how to organize the code. Recording the conventions where every build reads them, not only in this plan, stops that happening again.
8. **The route docstrings stay one line.** The first review flagged them as not NumPy style, and that was wrong. `docs/TECH_STACK.md` requires a one-line docstring on every operation. `docs/PLAN.md` explains why: FastAPI publishes the docstring as the operation's description.

The request for filters and pages left these open. The recommendations were accepted on 2026-12-07, and the plan follows them.

9. **The dashboard filters and pages the claims, not the API.**
   - The queue page already fetches every claim each refresh, and the counts need every claim anyway.
   - Paging in the API would need optional inputs, which `docs/TECH_STACK.md` rules out.
   - With 25 claims, doing it in the browser costs nothing.

   If the queue grows to thousands of claims, paging belongs in the API. That's worth deciding when the records move to Supabase on Week 2 Day 3, not now.
10. **One state at a time.** With five states, choosing several at once would add a control for little gain. Choosing the chosen count again, or "Show all claims", clears the filter.
11. **25 per page by default.** Today's 25 claims fit on one page, so the queue looks as it does now until someone chooses 10 or 50.
12. **The view goes in the address.** A reload or a shared link then shows the same claims, and the browser's Back button works as it does in most lists. The alternative, keeping the view only in the page's memory, would lose it on every reload, and on every visit to a claim and back.
13. **The paging bar sits below the list and sticks to the bottom of the screen.** That keeps it visible, as `docs/BRAND.md` asks, without covering the counts or the run panel at the top. Controls above the list would scroll off as soon as someone reads down a page of 50.

Building Phase 3 turned up one more, decided on 2026-12-07.

14. **An add-on's electronics limit is required, and null when it has none.** Only Electronics Plus has `electronics_per_item_limit`; the other add-ons used to leave the key out. Making it required and nullable keeps the rule that every response field is present, with no exception, and the generated type becomes `number | null`. The cost is that `get_policy`'s JSON gains that `null` on the other add-ons, and the agent's model sees it. The dashboard's check for the limit changed in the same phase, because it looked for the key's presence and would have found the wrong add-on.

Building Phase 5 turned up two more, decided on 2026-12-07.

15. **ESLint and prettier skip the generated `schema.ts`.** As generated, it fails prettier, and once formatted it still has 44 ESLint errors, such as an index signature where the rules want `Record`, and 1,765 lines against the 500-line limit. None is a fault anyone can fix: the next `npm run api:types` would bring them back. So `eslint.config.js` and `.prettierignore` leave it out, each with a comment saying why. `tsc` still type-checks it, and `npm run check:ts` fails if it's out of date. This is the one file excluded from the rules, and the reason is that no one writes it.
16. **An override lets `openapi-typescript` use TypeScript 6.** `openapi-typescript` 7.13 declares a peer dependency on TypeScript 5, so `npm install` refuses it next to the project's TypeScript 6.0.3. It works under TypeScript 6: the types it generates pass `tsc`, and its `--check` catches a stale file. An override in `package.json`, scoped to `openapi-typescript` alone, points it at the project's TypeScript, so there's one TypeScript in `node_modules`. The alternatives were worse: installing with `--legacy-peer-deps` turns the check off for every package, and going back to TypeScript 5 would downgrade the whole dashboard for a dev tool. When `openapi-typescript` declares TypeScript 6, the override can go.

Building Phase 6 turned up one more, decided on 2026-12-07.

17. **Prev and Next are marked `aria-disabled`, not `disabled`.** With the `disabled` attribute, pressing Next onto the last page disables the button the keyboard's focus is on, and the browser drops the focus to the page itself: no focus ring shows, and a screen reader loses its place. Prev onto the first page does the same. Marked `aria-disabled`, the button keeps the focus, looks and is announced as unavailable, and a press on it does nothing; that also covers a refresh that removes the page while Next has the focus. The button fades by mixing its colors into the panel's, not by opacity, so its focus ring shows at full strength. The alternatives were to move the focus to the other button at either end, which a refresh could still defeat, or to leave the focus drop as a known issue.

## Not in this plan

- **Route docstrings in NumPy style,** withdrawn for the reason given in Decision 8.
- **Surviving a killed process.** Phase 1 lists it under Known issues. Durable state is Week 2 Day 3's brief.
- **Working claims in parallel,** which is Week 2 Day 4's brief.
- **Sorting the queue, searching it, and choosing several states at once.** These weren't asked for, and Decision 10 explains the last.
- **The sign-off and payment button's focus.** It's `disabled` while its request runs, so it drops the keyboard's focus as Decision 17 describes. On success the form is replaced anyway; after a failure the button comes back, but the focus doesn't. Phase 6 found it, and `docs/STATUS.md` lists it under Known issues.
- **The pilot's Known issues about decisions,** such as payouts worked out wrong. They're about what the agent decides, not how the code is organized, so they stay listed in `docs/STATUS.md`.
