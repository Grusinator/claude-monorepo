# claude-monorepo

AI development using Claude for various projects. Each project is an app under
`apps/`, built into its own Docker image and run locally with Docker Compose.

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

## Working with Claude

Start a Claude Code session inside an app folder (for example `apps/demo-api`)
and Claude loads both the root [CLAUDE.md](CLAUDE.md) and that app's
`CLAUDE.md`, so it knows which project it is working on. From the repo root,
tell Claude which app you mean.
