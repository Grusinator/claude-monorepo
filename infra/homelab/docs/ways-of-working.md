# Ways of working

How humans and agents change the homelab and the software running on it. Builds on the
root `CLAUDE.md` (intake, red/green/refactor, definition of done); this adds what is
specific to infrastructure.

## Sources of truth

| What | Where |
|------|-------|
| Why we chose something | `docs/adr/` |
| What exists physically | `docs/hardware.md`, `docs/network.md`, `inventory/` (one file per node) |
| What should run | git (`kubernetes/`, `ansible/`) - the cluster converges to it |
| What is planned | `TASKS.md` and GitHub issues |
| How to fix things | `docs/runbooks/` |
| What happened | PRs, post-mortems in `docs/postmortems/` |

If reality and git disagree, git wins (or git is updated by PR). No undocumented changes.

## Flow of work

1. **Idea -> issue** with a brief (intake). Small fixes skip the intake.
2. **Decision needed?** Write an ADR (status `Proposed`) in the same PR as the design; it
   becomes `Accepted` when merged.
3. **Plan** in the issue/PR description: files, tests, risks, **blast radius**, rollback.
4. **Branch -> PR** (human or agent). Evidence attached (see `CLAUDE.md` -> Verification).
5. **Review**: automated checks + Claude review + one human approval.
6. **Merge -> GitOps** applies it (k8s), or a documented Ansible run applies it (hosts).
7. **Verify** in the dashboards; close the issue with a link to the evidence.

## Change classes

| Class | Examples | Rule |
|-------|----------|------|
| Standard (pre-approved) | Renovate patch bumps, scaling a dev app, adding a dashboard | PR + green CI; can merge any time |
| Normal | new service, Ansible role change, k8s upgrade, firewall rule | PR + review; apply in a maintenance window; rollback plan written |
| Risky | network/VLAN changes, control-plane changes, storage migration, anything touching prod data | as normal + backup verified first + you present + done when power is cheap and nobody needs the services |
| Emergency | fixing an outage | do what is needed, then a PR that records it within 24 h and a post-mortem |

Maintenance window (proposal): weekdays 10-15 or weekends, never in harvest/lambing peaks
unless urgent. Agents never apply risky changes.

## Roles

| Role | Who | Responsibility |
|------|-----|----------------|
| Owner | you | priorities, approvals, (you)-steps, merges, prod promotion |
| Architect / implementer | you + Claude Code (interactive) | designs, ADRs, larger changes |
| Implementer agents | headless Claude Code / local models | issues labelled for agents, via PRs |
| Reviewer agent | Claude in CI | first review of every PR |
| Ops agent | cron in cluster | reads health, proposes issues |

## Cadence

| When | What | Time |
|------|------|------|
| Daily (automatic) | digest: alerts, failed jobs, spend (power + AI), PRs waiting | 2 min read |
| Weekly | merge Renovate/security PRs, triage issues, label work for agents | 30 min |
| Monthly | review energy/cost report, capacity (do we need hardware?), access lists | 1 h |
| Quarterly | restore test, DR drill (rebuild a node from scratch), threat model and ADR review, model catalogue refresh | half day |

## Incidents

1. Stabilise first (restore service, roll back via git revert).
2. Record a timeline in the issue while it happens.
3. Blameless post-mortem within a week: what happened, impact, why, what we change.
   Actions become issues. Template: `docs/postmortems/TEMPLATE.md` (created with the first one).

## Documentation rules

- Every component has: what it is, where its config is, how to check health, how to back up
  and restore, and a runbook for its alerts.
- Diagrams as Mermaid in Markdown (render on GitHub, diff in PRs).
- Docs change in the same PR as the code they describe.
- (you)-steps are written so they can be followed without asking: exact menu paths, values,
  and how to check it worked.
