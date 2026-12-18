# Agents

## Which agents, for what

| Agent | Runs where | Triggered by | Can do | Cannot do |
|-------|-----------|--------------|--------|-----------|
| **Claude Code (interactive)** | your machine | you | everything this repo's `CLAUDE.md` allows, with your approval | - |
| **Implementer** (Claude Code headless / Agent SDK) | ephemeral pod in `agents` namespace (or a CI runner) | issue labelled `agent:implement` | branch, code, test, open PR | merge, push to `main`, touch prod, read prod secrets |
| **Reviewer** | CI on every PR | PR opened/updated | comment, request changes, post quality summary | approve its own work, merge |
| **Ops/triage** | cron in cluster | alerts, schedules | read metrics/logs, open issues with findings, propose PRs | `kubectl` write access, restarts (later: a small allowlist of safe actions) |
| **Local-model workers** | GPU node | queued batch tasks (docs, test generation, data labelling) | same as implementer, via LiteLLM `code` model | same limits |
| **OpenClaw** (formerly Clawdbot / Moltbot) - optional | own sandboxed namespace or VM | chat (our Matrix server, ADR-0012; Telegram possible) | personal-assistant tasks you approve; read-only queries to homelab APIs | any access to git credentials, cluster admin, mail sending without approval |

OpenClaw is powerful but has a large attack surface (it reads messages from the outside world
and acts on them; its skill marketplace has had malicious entries). If we run it: isolated
namespace, no shared secrets, egress allowlist, only reviewed skills pinned by version,
its own accounts, and every side-effect behind an approval.

## How agents work (the loop)

1. Work starts as an **issue** on the forge (GitHub now, Forgejo later) with a brief (root `CLAUDE.md` intake). Agents do not
   invent work; the ops agent may *propose* issues.
2. A label assigns it (`agent:implement`, `agent:docs`, `agent:tests`). One agent per issue.
3. The agent works on `agent/<issue>-<slug>`, follows the app's `CLAUDE.md` (red -> green ->
   refactor), and opens a **draft PR** with evidence (test/lint output).
4. CI runs; the reviewer agent comments; quality gates must pass.
5. A **human** reviews and merges. Merge = deploy to staging (GitOps).
6. Prod promotion is a separate human-approved PR.

## Sandboxing and least privilege

- Each run is an **ephemeral pod**: fresh checkout, no persistent home, deleted after.
- Runs as non-root, `restricted` Pod Security, read-only root FS, CPU/memory/time limits.
- **Credentials**: a short-lived token scoped to the one repo that can push branches and open
  PRs (`main` is protected): a GitHub App installation token now; on Forgejo a per-agent bot
  user with a scoped token, rotated automatically.
  An LLM key from LiteLLM with a budget. Nothing else.
- **Network**: egress allowlist (the forge, package registries, LiteLLM gateway). No access to
  LAB/IOT/MGMT, the k8s API, or other namespaces.
- Agents in **dev** may deploy to their own `*-dev` namespace via git only.
- All agent actions are attributable: commits signed as the bot, PR labels, gateway logs.

## Prompt injection

Agents read issues, web pages, logs and model outputs. Any of these can contain instructions.
Defences: the permissions above (an injected agent still can't merge, reach prod or exfiltrate
beyond the allowlist), human review of every PR, no auto-merge of agent PRs, and CI checks
that flag changes to workflows, `CLAUDE.md`, policies and secrets files for extra review
(CODEOWNERS).

## Cost control

- Per-agent monthly budget in LiteLLM; alert at 80 %, hard stop at 100 %.
- Default to local models for bulk work; Claude for planning, review and hard problems.
- Dashboard: tokens and kr per agent, per repo, per day.
