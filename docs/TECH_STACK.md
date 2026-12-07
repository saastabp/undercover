# Tech stack

- `backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: two agents, each LangChain's `create_agent` on OpenRouter. The queue agent (`agent/queue.py`) runs once per run, with a cap, keeps the run's to-do list in the backend and hands each claim to the claim agent through a tool; a middleware check sends it back to work if it tries to finish with claims missed. The claim agent (`agent/main.py`) has one entry point that takes a claim id and a thread id, and starts fresh for each claim. Both reach claims, runs and their instructions only through the backend's API, and the claim agent reads the policy wording and the claims manual a section at a time. Both use `deepseek/deepseek-v4.1-flash` with low reasoning effort by default, with OpenRouter's `require_parameters` so that only providers supporting every parameter sent are used. The model in the environment variable `MODEL_NAME`, such as `openrouter/free`, overrides it, with neither setting. Their harness is LangChain middleware: `ToolRetryMiddleware` retries a backend call that fails with a network error or a 5xx, `ModelCallLimitMiddleware` stops a claim agent at 30 model calls, and the queue agent's missed-claims check is an `after_model` hook.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`.
