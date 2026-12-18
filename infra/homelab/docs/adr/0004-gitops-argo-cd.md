# 0004. GitOps with Argo CD

Status: Proposed
Date: 2026-12-18

## Context
Humans and agents will change what runs in the cluster. Changes must be reviewed, reversible
and visible; nobody (and no agent) should need cluster-admin to deploy.

## Decision
**Argo CD** syncs `infra/homelab/kubernetes/` from `main` (app-of-apps / ApplicationSets).
Ansible installs Argo CD once; everything after that is git. Self-heal on; manual edits revert.

## Alternatives considered
- **Flux** - lighter and very good; no built-in UI. Argo CD's UI gives the owner an easy
  overview of what is deployed and healthy, which matters with many agent-made changes.
- Push deploys from CI (`kubectl apply` in Actions) - needs cluster credentials in CI.

## Consequences
Deploy = merge. Rollback = revert. CI never holds cluster credentials. Argo CD itself must be
monitored and backed up (its config is in git, so a rebuild is a re-bootstrap).
