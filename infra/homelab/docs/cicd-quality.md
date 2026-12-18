# CI/CD and code quality

## Pipeline

```mermaid
flowchart LR
  pr[PR opened] --> lint[lint + format<br/>ruff, yamllint, ansible-lint,<br/>kubeconform, hadolint]
  lint --> test[tests + coverage<br/>pytest, Molecule]
  test --> sec[security<br/>gitleaks, Semgrep/CodeQL,<br/>dependency review]
  sec --> build[image build<br/>buildx, multi-arch if needed]
  build --> scan[Trivy scan, SBOM syft,<br/>cosign sign]
  scan --> review[Claude review +<br/>quality gate (Sonar)]
  review --> human[human review]
  human --> merge[merge to main]
  merge --> push[push image to GHCR]
  push --> bump[PR/commit bumps tag<br/>in staging overlay]
  bump --> argo[Argo CD syncs staging]
  argo --> promote[promote PR -> prod overlay]
```

## Where CI runs

- **GitHub-hosted runners** for most jobs (free minutes, zero maintenance, isolated).
- **Self-hosted ephemeral runners** via Actions Runner Controller (ARC) in the cluster for:
  GPU jobs, big builds, jobs needing LAB access (deploy checks), and to save minutes.
  Ephemeral = one job per pod, then destroyed. Never used for PRs from forks.
- Path filters: a change in `apps/demo-api/` only runs demo-api's jobs.
- Reusable workflows in `.github/workflows/` (repo root, shared) called per app.

## Quality gates (must pass to merge)

| Gate | Tool | Rule |
|------|------|------|
| Format & lint | ruff, yamllint, ansible-lint, hadolint, markdownlint | zero errors |
| Tests | pytest / Molecule | all green |
| Coverage | pytest-cov -> Sonar | new code >= 80 % (tunable per app) |
| Maintainability | SonarQube Community Build (self-hosted) | no new bugs/vulnerabilities, rating A on new code |
| Secrets | gitleaks | none |
| SAST | Semgrep (or CodeQL if repo is public/has GHAS) | no high findings |
| Dependencies | GitHub dependency review, Renovate | no known-critical CVEs introduced |
| Images | Trivy | no fixable critical/high CVEs |
| K8s manifests | kubeconform + Kyverno CLI | valid, policy-compliant |
| Review | 1 human approval; Claude review comments resolved | |

Scores (coverage, Sonar ratings, CVE counts, lead time, change-failure rate) go to a
Grafana dashboard so trends are visible per app.

## Code review

- **Automated**: Claude reviews each PR (Claude Code GitHub Action / code review), focusing
  on correctness, security and the repo's `CLAUDE.md` rules. Findings are comments, not
  approvals.
- **Human**: required approval for merge (branch protection). CODEOWNERS requires the owner
  for `.github/`, `infra/homelab/kubernetes/platform/`, policies and any `CLAUDE.md`.
- PRs are small (< ~400 lines diff where possible) with the evidence from "Prove it".

## Release and deploy

- Images tagged with git SHA (+ semver for apps that release). Never `latest`.
- Renovate opens PRs for dependency, base image, Helm chart and Ansible collection updates;
  patch updates of dev tooling can auto-merge after CI, everything else needs review.
- Rollback = revert the commit that bumped the tag; Argo CD syncs back.
- DORA-style metrics tracked: deploy frequency, lead time, change failure rate, time to restore.
