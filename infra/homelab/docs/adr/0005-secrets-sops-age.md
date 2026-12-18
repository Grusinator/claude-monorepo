# 0005. Secrets in git with SOPS + age

Status: Proposed
Date: 2026-12-18

## Context
Ansible and Kubernetes both need secrets (API tokens, DB passwords, Tailscale keys). They must
be versioned and reviewable without being readable in git.

## Decision
Encrypt secret files with **SOPS** using **age** keys (`*.sops.yaml`). Recipients: the cluster
key (bootstrap node + offline backup) and each admin. Argo CD decrypts via KSOPS; Ansible via
`community.sops`. Agents get no decryption key.

## Alternatives considered
- **Sealed Secrets** - k8s only, not usable from Ansible.
- **Ansible Vault** - Ansible only; would mean two systems.
- **OpenBao/Vault + External Secrets** - best for rotation and many secrets; more to run.
  Candidate for phase 9.

## Consequences
Losing the age keys = losing the secrets: the cluster key is backed up offline (paper/USB in a
safe place) as a **(you)** step. Key rotation means re-encrypting files (scriptable).
