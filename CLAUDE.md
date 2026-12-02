# Monorepo guide for Claude

This repo holds several independent projects, run locally with Docker Compose:

- `apps/<name>/`: code we write; each app builds its own Docker image.
- `services/<name>/`: off-the-shelf software (e.g. Home Assistant) that we only
  configure and run from its official image. No source code lives here.

All of it runs on one machine for now. The same images can later be pushed
to a registry and deployed somewhere bigger (a VM, Kubernetes, etc.).

## Which project am I working on?

- Every project lives in `apps/<name>/` or `services/<name>/` and has its own `CLAUDE.md`.
  Below, "app" means either.
- **Work out the active app before editing anything:**
  1. If the session was started inside an app's folder, that is the app.
  2. Otherwise, use the app the user names, or the app that owns the files in question.
  3. If it is still unclear, ask. Do not guess.
- Once you know the app, read its `CLAUDE.md` and follow it.
- Stay inside that app's folder. Change another app, or shared root files
  (`compose.yaml`, this file, `.gitignore`), only when the user asks or the task
  clearly needs it, and say so when you do.

## Layout

```
CLAUDE.md          this file: rules for the whole repo
compose.yaml       root Compose file; it `include:`s each app's and service's compose.yaml
apps/
  <app-name>/
    CLAUDE.md      what the app is, how to run and test it
    Dockerfile
    compose.yaml   the app's services (ports, env, volumes)
    ...source...
services/
  <service-name>/
    CLAUDE.md      what it is, where its data lives, how to back it up
    compose.yaml   official image, ports, volumes
```

## Apps

| App | Path | Stack | Local URL |
|-----|------|-------|-----------|
| demo-api | `apps/demo-api` | Python 3.12, FastAPI, uv | http://localhost:8000 |
| home-assistant | `services/home-assistant` | Official image (home automation) | http://localhost:8123 |
| farm-suite | `apps/farm-suite` | Research and specs (umbrella for the modules below) | – |
| markregister | `apps/farm-suite/markregister` | Python 3.12, FastAPI, PostGIS, Caddy, uv | https://localhost (phones: https://&lt;LAN IP&gt;), dev: http://localhost:8001 |

Update this table whenever an app is added, removed or moved to a new port.
Ports 8000-8099 are for our own apps; services keep their usual port (8123 for Home Assistant).
markregister's Caddy also takes ports 80 and 443 on the host.

## Rules for our own apps (`apps/`)

- An app is self-contained: its own dependencies, Dockerfile, tests and compose.yaml.
  Apps do not import each other's code. If shared code is ever needed, put it in
  `libs/<name>/` and treat it as its own project.
- Each app picks a unique host port (8000, 8001, ...) and records it in the table above.
- Configuration comes from environment variables, never hard-coded secrets.
  Commit `.env.example`; never commit `.env`.
- Containers run as a non-root user and expose a `GET /health` endpoint (or equivalent)
  so Compose and any future orchestrator can health-check them.

## Rules for services (`services/`)

- Use the official image. Prefer a stable tag; pin a version if an update ever breaks things.
- Persistent data goes in a named Docker volume, never in git. Document how to back it up
  in the service's `CLAUDE.md`.
- Set `restart: unless-stopped` so it comes back after a reboot.

## Common commands (run from the repo root)

```powershell
docker compose up --build -d          # build and start every app
docker compose up --build demo-api    # one app
docker compose pull                   # fetch newer images for services
docker compose ps
docker compose logs -f demo-api
docker compose down
```

## Adding a new app or service

1. Create `apps/<app-name>/` with a `Dockerfile`, `compose.yaml` and `CLAUDE.md`
   (copy `apps/demo-api` as a starting point for Python apps).
   For a service, create `services/<name>/` with `compose.yaml` and `CLAUDE.md`.
2. Add its compose.yaml to the `include:` list in the root `compose.yaml`.
3. Add a row to the Apps table above.
