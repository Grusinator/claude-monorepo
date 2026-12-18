# 0010. Self-hosted git forge: Forgejo (GitHub until the move)

Status: Accepted (by the owner, 2026-12-18)
Date: 2026-12-18

## In plain words
Forgejo is "our own GitHub": the same kind of web page with repos, issues, pull requests,
code review, CI pipelines and a container registry - just running on our own cluster. It is
open source and run by a non-profit; Codeberg.org (a public code-hosting site in Germany) runs
on it. You work with it the same way as GitHub: `git push`, open a PR in the browser, CI runs.

## Context
The owner wants code on an internal forge ("GitLab or similar") with CI/CD deploying to the
cluster. For now only claude-monorepo moves. Hardware is laptops (8-16 GB RAM) and electricity
is a cost. Preference for open-source and ethically sound tools.

## Decision
Run **Forgejo** in the cluster (phase 5) as the primary forge: git, issues, pull requests,
reviews, container/package registry, and **Forgejo Actions** (GitHub Actions-compatible
workflow syntax) with runners in the cluster. Until it runs, stay on GitHub.

- Push-mirror every repo to **GitHub (private)** as off-site backup and as the **bootstrap
  source**: if the cluster (and with it Forgejo) is lost, Argo CD is re-bootstrapped from the
  GitHub mirror, then Forgejo is restored from backup.
- Argo CD reads from Forgejo in normal operation.
- Agents and Claude review run as Forgejo Actions jobs (`claude -p` + Forgejo API for comments).
- Renovate, SonarQube, Trivy etc. work the same as on GitHub.

## Alternatives considered
- **GitLab CE** - most complete (built-in CI, registry, approvals, an official Claude Code
  GitLab CI integration), but needs ~4-8 GB RAM and noticeable idle CPU: a large share of a
  laptop cluster and of the power budget. Reconsider when there is a bigger always-on node.
- **Gitea** - Forgejo's origin; Forgejo is the community-governed (non-profit Codeberg e.V.)
  fork, which fits the open-source/ethical preference.
- **Stay on GitHub** - zero maintenance and the best agent integrations, but not internal.

## Consequences
- We run, back up and upgrade a critical service ourselves (CloudNativePG database +
  repository volume, both in the backup plan).
- Some GitHub-only conveniences (Claude Code GitHub Action, Dependabot, CodeQL) are replaced
  by our own CI jobs and Renovate/Semgrep.
- Workflows written for GitHub Actions mostly run unchanged on Forgejo Actions, so moving
  repos is cheap.
