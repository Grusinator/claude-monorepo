# 0009. Home Assistant and production stay outside the cluster until phase 9

Status: Proposed
Date: 2026-12-18

## Context
Home Assistant and the running farm apps (e.g. markregister) work today on the main desktop
with Docker Compose. The cluster will be experimental for months: reinstalls, network
changes, sleeping nodes.

## Decision
Keep Home Assistant and production apps where they are. The cluster hosts dev/staging, CI,
AI and agents. Production moves only when phase 9 (HA control plane, replicated storage,
tested backups and DR) is done, one service at a time, each with its own brief.

## Alternatives considered
- Move everything now - farm operations would depend on an unproven platform.

## Consequences
Two ways of running things for a while (Compose and k8s). Apps should be built as containers
with env config and `/health` (already a repo rule), so the move is a deploy, not a rewrite.
