# Status

The pilot is being built in the phases of `docs/PLAN.md`. `docs/ARCHITECTURE.md` maps the components and how control passes between them.

## Built

- **Phase 1, the records and the read API.** The backend keeps UnderCover's records in SQLite, seeded from six files in `data/` (never `data/evals/`). It serves the claims queue (oldest first), each claim in full, policies with their plan limits and add-ons, customers' previous claims (with no personal details), the policy wording, the agent's instructions (a placeholder until Phase 3) and the handlers. Every request is logged on entry and exit with a request ID and its duration, and every error response is logged at `ERROR` level.
- **Phase 2, claim states, decisions, payments, sign-off and payment confirmation.** A claim moves `waiting` → `in_progress` → `decided`, or through `waiting_for_signoff` when an approval is over the $1,000 payout approval limit, and a run that ends without a decision returns it to `waiting`. The backend enforces the rules: `pay_claim` pays only approvals of $1,000 or less, as the UnderCover Agent; a handler's `sign_off` approves a larger payout without paying it; and only `confirm_payment`, by a named handler, pays it. Every payment records who authorized it. Each rule logs its key operations with the request's ID.

Still the hello-world skeleton:

- `agent/`: the entry point `run(claim_id, thread_id)`, with one tool that calls the health route
- `dashboard/`: one page that shows whether the backend is up
- `e2e/`: one test of that page

## How to run it

| Command | What it does |
|---|---|
| `npm run dev` | Starts the backend on port 8000 and the dashboard on port 5173 |
| `uv run -m backend.reset` | Deletes the database and seeds it again from `data/` |
| `npm run check` | Runs every check: Python, TypeScript and end-to-end |

The database is `backend/undercover.db`, created and seeded the first time the backend starts. Set `UNDERCOVER_DB` to use another file.

## The API

| Method and path | `operation_id` |
|---|---|
| `GET /api/health` | `health` |
| `GET /api/claims` | `list_claims` |
| `GET /api/claims/{claim_id}` | `get_claim` |
| `GET /api/policies/{policy_id}` | `get_policy` |
| `GET /api/customers/{customer_id}/history` | `get_claim_history` |
| `GET /api/policy-wording` | `get_policy_wording` |
| `GET /api/instructions` | `get_instructions` |
| `GET /api/handlers` | `list_handlers` |
| `POST /api/claims/{claim_id}/start` | `start_claim` |
| `POST /api/claims/{claim_id}/release` | `release_claim` |
| `POST /api/claims/{claim_id}/steps` | `record_step` |
| `GET /api/claims/{claim_id}/steps` | `list_steps` |
| `POST /api/claims/{claim_id}/decision` | `record_decision` |
| `POST /api/claims/{claim_id}/payments` | `pay_claim` |
| `POST /api/claims/{claim_id}/sign-off` | `sign_off` |
| `POST /api/claims/{claim_id}/confirm-payment` | `confirm_payment` |
