# Tech stack

- `backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: LangChain's `create_agent` on OpenRouter, with one entry point that takes a claim id and a thread id. It reaches claims, the policy wording and the claims manual, and its instructions only through the backend's API, and reads the documents a section at a time. It uses `deepseek/deepseek-v4.1-flash` with low reasoning effort by default, with OpenRouter's `require_parameters` so that only providers supporting every parameter sent are used. The model in the environment variable `MODEL_NAME`, such as `openrouter/free`, overrides it, with neither setting. Its harness is LangChain middleware: `ToolRetryMiddleware` retries a backend call that fails with a network error or a 5xx, and `ModelCallLimitMiddleware` stops a run at 30 model calls.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`.
