# Code standards

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary.  Public functions and classes should use NumPy style comments.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. TypeScript: strict mode, never `any`.

## Code organization

1. One home for each name and value. A name or value used in more than one module is defined once, in the module that owns it. Numbers and text get names, such as a timeout, a limit or the length of an ID.
2. Copies across the API are checked, not shared. The agent reaches the backend only through its API. Where it needs the backend's names, it keeps one copy in `agent/api.py`, and a test compares that copy with the backend's.
3. Every API operation has a Pydantic response model, and every request body a request model, so the backend never returns or reads an untyped `dict`. The dashboard's types are generated from the OpenAPI schema (`npm run api:types`), never written by hand.
4. Routes are thin. Each area's routes sit in `backend/routes/`. SQL sits in the modules that own the records, never in a route.
5. Imports go one way. Each package's modules sit in layers, and a module imports only from the layers below its own. `tests/test_layers.py` and `dashboard/src/layers.test.ts` enforce the layers; give a new module its layer when you add it.
6. One module, one job. An agent's module holds that agent. Code both agents use sits in a module of its own, such as `agent/api.py`, `agent/llm.py` or `agent/report.py`, never in one agent's module for the other to import.
7. No work on import. Importing a module defines things and does nothing else. Loading `.env` and setting up logging are the entry point's job.
8. Shared components and test helpers have their own files. A component used on more than one page has its own file. A test helper's file name says what it is (`*.testUtils.tsx`). Values shared by e2e specs sit in `e2e/helpers.ts`.
