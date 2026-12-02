# claude-monorepo

AI development using Claude for various projects. Our own apps live under `apps/`
(each built into its own Docker image); off-the-shelf software such as Home
Assistant lives under `services/`. Everything runs locally with Docker Compose.
Buildable hardware projects (robotics, IoT) live under `hardware-projects/`.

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

## Hardware projects

| Project | What it is |
|---------|------------|
| [hardware-projects/](hardware-projects/) | Ground rules, standard layout and lifecycle for hardware builds (off-the-shelf electronics, 3D printing, firmware) |
| [hardware-projects/sheep-virtual-fence/](hardware-projects/sheep-virtual-fence/) | **FlockFence**: a solar-powered GPS virtual-fence collar for sheep, with a LoRa base station and a web server |

## Working with Claude

Start a Claude Code session inside an app folder (for example `apps/demo-api`)
and Claude loads both the root [CLAUDE.md](CLAUDE.md) and that app's
`CLAUDE.md`, so it knows which project it is working on. From the repo root,
tell Claude which app you mean.
