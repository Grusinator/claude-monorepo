# claude-monorepo

AI development using Claude for various projects. Our own apps live under `apps/`
(each built into its own Docker image); off-the-shelf software such as Home
Assistant lives under `services/`. Everything runs locally with Docker Compose.

## Quick start

Requires Docker Desktop.

```powershell
docker compose up --build -d
```

Then open http://localhost:8000/docs for the demo API.

## Apps

| App | Path | What it is |
|-----|------|------------|
| demo-api | [apps/demo-api](apps/demo-api) | Example Python (FastAPI + uv) service |
| home-assistant | [services/home-assistant](services/home-assistant) | Home automation hub, http://localhost:8123 |

## Working with Claude

Start a Claude Code session inside an app folder (for example `apps/demo-api`)
and Claude loads both the root [CLAUDE.md](CLAUDE.md) and that app's
`CLAUDE.md`, so it knows which project it is working on. From the repo root,
tell Claude which app you mean.
