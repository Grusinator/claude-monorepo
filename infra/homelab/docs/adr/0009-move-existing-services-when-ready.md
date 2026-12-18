# 0009. Move existing services onto the cluster when it is ready

Status: Proposed
Date: 2026-12-18 (revised the same day: nothing is in real production yet)

## Context
Home Assistant and the farm apps (e.g. markregister) run on the main desktop with Docker
Compose. None of them is in real production yet, so we may experiment. Home Assistant does
control heating, so a long outage there is still a nuisance.

## Decision
- Apps (markregister, demo-api, the farm solution) move to the cluster as soon as phase 3
  (k3s + Argo CD + backups) works, one at a time, each with a short brief.
- Home Assistant moves last (it needs host networking/multicast and USB devices are possible),
  and only if there is a benefit.
- The Compose setup stays runnable as a fallback until an app has run on the cluster for a
  month without trouble.
- When something goes into real production, it gets the phase 9 treatment first (backups
  tested, monitoring, alerts).

## Alternatives considered
- Keep everything outside until phase 9 (the first version of this ADR) - too cautious when
  nothing is in production; slows learning.
- Move everything at once - one problem could take all services down together.

## Consequences
Apps must be containers with env config and `/health` (already a repo rule), so the move is
a deploy, not a rewrite.
