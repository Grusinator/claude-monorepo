# CI/CD and code quality

**Forge**: GitHub today; **Forgejo** in the cluster from phase 5 (ADR-0010), with every repo
push-mirrored to GitHub as off-site backup. Forgejo Actions use the GitHub Actions workflow
syntax, so the pipeline below is written once and moves with the repos. "PR" below means a
pull request on whichever forge is primary.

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
  merge --> push[push image to registry<br/>GHCR, later Forgejo]
  push --> bump[PR/commit bumps tag<br/>in staging overlay]
  bump --> argo[Argo CD syncs staging]
  argo --> promote[promote PR -> prod overlay]
```

## Where CI runs

- **Until the move**: GitHub-hosted runners for most jobs; self-hosted ephemeral runners
  (Actions Runner Controller) in the cluster for GPU jobs, big builds and LAB access.
- **After the move**: **Forgejo runners** in the cluster, ephemeral (one job per pod), image
  builds with BuildKit (rootless) - no Docker socket mounted. Heavy jobs are `flexible` class
  and may wait for cheap power; PR checks are `interactive` and run at once.
- Runners are never used for PRs from forks or unknown users.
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
| Dependencies | Renovate + OSV-Scanner (GitHub dependency review while on GitHub) | no known-critical CVEs introduced |
| Images | Trivy | no fixable critical/high CVEs |
| K8s manifests | kubeconform + Kyverno CLI | valid, policy-compliant |
| Review | 1 human approval; Claude review comments resolved | |

Scores (coverage, Sonar ratings, CVE counts, lead time, change-failure rate) go to a
Grafana dashboard so trends are visible per app.

## Code review

- **Automated**: Claude reviews each PR, focusing on correctness, security and the repo's
  `CLAUDE.md` rules. On GitHub via the Claude Code GitHub Action; on Forgejo as a CI job that
  runs `claude -p` on the diff and posts comments through the Forgejo API (a small reusable
  workflow we write). Findings are comments, not approvals. A local model can do a cheap first
  pass (style, obvious bugs) once a bigger GPU exists.
- **Human**: required approval for merge (branch protection). CODEOWNERS requires the owner
  for `.github/`, `infra/homelab/kubernetes/platform/`, policies and any `CLAUDE.md`.
- PRs are small (< ~400 lines diff where possible) with the evidence from "Prove it".

## Release and deploy

- Images go to GHCR now and to Forgejo's built-in container registry after the move.
- Images tagged with git SHA (+ semver for apps that release). Never `latest`.
- Renovate opens PRs for dependency, base image, Helm chart and Ansible collection updates;
  patch updates of dev tooling can auto-merge after CI, everything else needs review.
- Rollback = revert the commit that bumped the tag; Argo CD syncs back.
- DORA-style metrics tracked: deploy frequency, lead time, change failure rate, time to restore.
