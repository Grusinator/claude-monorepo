# demo-api

You are working on **demo-api**: a small example Python web service (FastAPI)
that shows the pattern every Python app in this monorepo follows. Repo-wide
rules are in the root `CLAUDE.md`; this file covers only this app.

## Stack

- Python 3.12 in the container (3.11+ supported locally), FastAPI, Uvicorn
- [uv](https://docs.astral.sh/uv/) for dependencies (`pyproject.toml` + `uv.lock`)
- pytest + httpx for tests, ruff for lint and formatting
- Settings via `pydantic-settings`, environment variables prefixed `DEMO_API_`

## Layout

```
src/demo_api/main.py     FastAPI app and routes
src/demo_api/config.py   Settings (env vars)
tests/                   pytest tests
Dockerfile               multi-stage build with uv, runs as non-root
compose.yaml             service definition, host port 8000
.env.example             documented env vars (copy to .env)
```

## Commands (run from `apps/demo-api`)

```powershell
uv sync                                   # create .venv with dev deps
uv run pytest                             # tests
uv run ruff check . ; uv run ruff format .
uv run uvicorn demo_api.main:app --reload # run without Docker, http://localhost:8000
uv add <package>                          # add a dependency (updates uv.lock)
```

With Docker (from the repo root):

```powershell
docker compose up --build demo-api
```

API docs: http://localhost:8000/docs. Health check: `GET /health`.

## Conventions

- Keep `uv.lock` committed and in sync: change dependencies with `uv add` / `uv remove`.
- Every new route gets a test in `tests/`.
- New settings go in `config.py` and are documented in `.env.example`.
- Items are stored in memory; this is a demo, not a pattern to copy for real data.
