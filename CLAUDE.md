# Monorepo guide for Claude

This repo holds several independent projects, run locally with Docker Compose:

- `apps/<name>/`: code we write; each app builds its own Docker image.
- `services/<name>/`: off-the-shelf software (e.g. Home Assistant) that we only
  configure and run from its official image. No source code lives here.
- `hardware-projects/<name>/`: buildable hardware (robotics, IoT): docs, BOM, enclosure,
  firmware, server, tools. Read `hardware-projects/README.md` (ground rules, standard layout,
  lifecycle) before working there; its safety rules apply. Start new ones from `_template/`.
- `infra/<name>/`: infrastructure as code for the machines and network the apps run on
  (provisioning, Ansible, Kubernetes, monitoring). Not in Compose. Its `CLAUDE.md` has extra
  safety rules because changes touch real machines and the network.

All of it runs on one machine for now. The same images can later be pushed
to a registry and deployed somewhere bigger (a VM, Kubernetes, etc.).

## Which project am I working on?

- Every project lives in `apps/<name>/`, `services/<name>/`, `hardware-projects/<name>/` or `infra/<name>/`
  and has its own `CLAUDE.md` (hardware projects: `README.md` and `TASKS.md`).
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
infra/
  <name>/
    CLAUDE.md      what it manages, rules, how to verify changes
    TASKS.md       phases and open questions
    docs/          architecture, design docs, adr/, runbooks/
```

## Apps

| App | Path | Stack | Local URL |
|-----|------|-------|-----------|
| demo-api | `apps/demo-api` | Python 3.12, FastAPI, uv | http://localhost:8000 |
| home-assistant | `services/home-assistant` | Official image (home automation) | http://localhost:8123 |
| homelab | `infra/homelab` | Ansible, PXE, k3s, Argo CD (phase 2 built, rest designed) | not in Compose |
| sheep-virtual-fence (FlockFence) | `hardware-projects/sheep-virtual-fence` | Arduino firmware, Python FastAPI server (pytest) | not in Compose |

Update this table whenever an app is added, removed or moved to a new port.
Ports 8000-8099 are for our own apps; services keep their usual port (8123 for Home Assistant).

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

## Tasks and briefs

Each app and service keeps a `TASKS.md` next to its `CLAUDE.md` (create it with the first
feature). It holds one brief per feature (see "Feature intake" below) and the task list.
Tick `[x]` only when the work is actually in the repo. Mark steps that need the user's own
hands (physical devices, logins, 2FA codes, router settings) with **(you)**.

## Feature intake: be insistent

Before planning any feature, Claude **must** collect a complete brief from the user. Ask for
every item below that is not already answered in `TASKS.md`, the docs or the conversation.
Do not skip items because they seem obvious, and do not fill gaps with guesses.

- **Goal:** what problem it solves and for whom. Why now?
- **Behaviour:** acceptance criteria as Given/When/Then, one per behaviour.
- **Out of scope:** what this feature explicitly does *not* do.
- **Edge cases and errors:** empty/invalid input, device offline, network or cloud API down,
  timeouts, duplicates, restarts. What should happen in each?
- **Data:** what is stored, where, how long, and how it is backed up.
- **Config and secrets:** new env vars, API keys, accounts, and where they come from.
- **Interfaces:** endpoints, UI, ports, other apps or services it talks to.
- **Constraints:** performance, security, privacy, cost, hardware limits.
- **Verification:** how we will know it works (tests, a manual check, a screenshot).

Rules for the intake:
- Ask in rounds, grouped and numbered, so the answers are easy to give. Keep asking until
  every item has an answer. Push back on vague answers ("make it work well") and ask for
  something concrete and testable.
- If the user says "you decide", propose a specific default and get an explicit yes.
- Write the agreed brief into the app's `TASKS.md` and show it before moving on.
- Only small fixes (typos, renames, one-line changes) skip the intake.

## How we build features

For anything non-trivial, follow these steps in order:

1. **Intake.** Get the complete brief (above). No brief, no plan.
2. **Plan.** Explore the relevant code, then propose a short plan: files touched, tests to
   write, new dependencies, risks. Wait for approval before writing code.
3. **Red.** Write tests for each acceptance criterion. Run them and show they fail for the
   right reason. Stop and let the user review the tests before implementing.
4. **Green.** Implement the minimum code to make the tests pass. Run the tests after each step.
5. **Refactor.** Clean up while keeping all tests green.
6. **Prove it.** Show the test, lint and format output (see the app's `CLAUDE.md` for commands,
   e.g. `uv run pytest` and `uv run ruff check .`). Also run `docker compose config` and, if
   the Dockerfile or compose file changed, build the image and check `GET /health`.
   For UI changes, provide a screenshot.

Services (`services/`) have no code to test: instead show `docker compose config`, the
service's own config check where it has one (Home Assistant: Developer tools → Check
configuration, or `docker compose exec home-assistant python -m homeassistant --script check_config -c /config`),
and logs after a restart with no new errors.

## Engineering rules

- **Never modify, weaken, skip or delete a test to make it pass.** If a test seems wrong,
  stop and ask.
- Do not build anything listed as out of scope, and do not add features nobody asked for.
- Follow existing patterns in the app before introducing new libraries or structures.
  Ask before adding a dependency; pin it through the lockfile (`uv add` for Python apps).
- Never commit secrets, tokens or `.env` files. Document every setting in `.env.example`.
- Large binary files (media, datasets, backups, database dumps) do not belong in git.
- Keep each app's `CLAUDE.md`, `TASKS.md` and the Apps table in this file current.
- Report honestly: if something failed or was skipped, say so with the output.

## Definition of done

A task is done only when:
- [ ] Every acceptance criterion has a test (or, for services, a documented check), and all pass
- [ ] Test, lint and format output has been shown as evidence (not just "it works")
- [ ] Docs, `CLAUDE.md` and `TASKS.md` are updated
- [ ] Changes are committed on a branch and a PR is open with a short summary

## Git workflow

- Never commit directly to `main`.
- One branch per task: `feature/<short-name>`, `fix/<short-name>` or `docs/<short-name>`
  (a Claude Code session branch such as `claude/...` is fine for the task it was made for).
- Small, logical commits with clear messages.
- When done: push and open a PR. The user reviews and merges.

## Hardware projects

- FlockFence server: `cd hardware-projects/sheep-virtual-fence/server; pip install -r requirements.txt; pytest`
- FlockFence firmware (Arduino): build/flash scripts in `hardware-projects/sheep-virtual-fence/firmware/scripts/` (PowerShell).
- Firmware that can't run in CI: put the logic in testable form (as with `supervisor_model.py`
  and `tools/collar_bench.py`), test that, and describe how to verify on real hardware.
- Firmware secrets go in `secrets.h` (never in git); only `secrets.example.h` is committed.
- No custom PCBs; safe defaults on; document trade-offs. Parametric CAD source (OpenSCAD) is
  fine in git, exported binaries and photos are not.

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
