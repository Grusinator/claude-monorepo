# Monorepo guide for Claude

This repo holds several independent apps. Each app is built into its own Docker
image and run locally with Docker Compose. The same images can later be pushed
to a registry and deployed somewhere bigger (a VM, Kubernetes, etc.).

## Which project am I working on?

- Every app lives in `apps/<app-name>/` and has its own `CLAUDE.md`.
- **Work out the active app before editing anything:**
  1. If the session was started inside `apps/<app-name>/`, that is the app.
  2. Otherwise, use the app the user names, or the app that owns the files in question.
  3. If it is still unclear, ask. Do not guess.
- Once you know the app, read `apps/<app-name>/CLAUDE.md` and follow it.
- Stay inside that app's folder. Change another app, or shared root files
  (`compose.yaml`, this file, `.gitignore`), only when the user asks or the task
  clearly needs it, and say so when you do.

## Layout

```
CLAUDE.md          this file: rules for the whole repo
compose.yaml       root Compose file; it `include:`s each app's compose.yaml
apps/
  <app-name>/
    CLAUDE.md      what the app is, how to run and test it
    Dockerfile
    compose.yaml   the app's services (ports, env, volumes)
    ...source...
```

## Apps

| App | Path | Stack | Local URL |
|-----|------|-------|-----------|
| demo-api | `apps/demo-api` | Python 3.12, FastAPI, uv | http://localhost:8000 |

Update this table whenever an app is added, removed or moved to a new port.

## Rules for every app

- An app is self-contained: its own dependencies, Dockerfile, tests and compose.yaml.
  Apps do not import each other's code. If shared code is ever needed, put it in
  `libs/<name>/` and treat it as its own project.
- Each app picks a unique host port (8000, 8001, ...) and records it in the table above.
- Configuration comes from environment variables, never hard-coded secrets.
  Commit `.env.example`; never commit `.env`.
- Containers run as a non-root user and expose a `GET /health` endpoint (or equivalent)
  so Compose and any future orchestrator can health-check them.

## Common commands (run from the repo root)

```powershell
docker compose up --build -d          # build and start every app
docker compose up --build demo-api    # one app
docker compose ps
docker compose logs -f demo-api
docker compose down
```

## Adding a new app

1. Create `apps/<app-name>/` with a `Dockerfile`, `compose.yaml` and `CLAUDE.md`
   (copy `apps/demo-api` as a starting point for Python apps).
2. Add its compose.yaml to the `include:` list in the root `compose.yaml`.
3. Add a row to the Apps table above.
