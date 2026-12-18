# Architecture Decision Records

One file per decision: `NNNN-short-title.md`, never renumbered. A changed decision gets a new
ADR that supersedes the old one (and the old one's status is set to `Superseded by NNNN`).

Status: `Proposed` -> `Accepted` (after the open questions in `TASKS.md` are answered and
the PR is merged) -> maybe `Superseded` / `Deprecated`.

| # | Decision | Status |
|---|----------|--------|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-bare-metal-ubuntu-pxe-ansible.md) | Bare-metal Ubuntu LTS via PXE autoinstall, configured by Ansible | Proposed |
| [0003](0003-k3s.md) | k3s as the Kubernetes distribution | Proposed |
| [0004](0004-gitops-argo-cd.md) | GitOps with Argo CD | Proposed |
| [0005](0005-secrets-sops-age.md) | Secrets in git with SOPS + age | Proposed |
| [0006](0006-remote-access-tailscale.md) | Remote access via Tailscale; nothing exposed directly | Proposed |
| [0007](0007-llm-gateway-litellm.md) | One LLM gateway (LiteLLM) in front of all model backends | Proposed |
| [0008](0008-energy-aware-workload-classes.md) | Energy-aware workload classes and node sleep | Proposed |
| [0009](0009-production-stays-outside-cluster.md) | Home Assistant and production stay outside the cluster until phase 9 | Proposed |

## Template

```markdown
# NNNN. Title

Status: Proposed | Accepted | Superseded by NNNN
Date: YYYY-MM-DD

## Context
What forces are at play; what problem we solve.

## Decision
What we do.

## Alternatives considered
Option - why not.

## Consequences
Good, bad, and what we must now do.
```
