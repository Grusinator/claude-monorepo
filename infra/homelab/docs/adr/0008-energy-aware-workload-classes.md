# 0008. Energy-aware workload classes and node sleep

Status: Proposed
Date: 2026-12-18

## Context
Electricity is a major running cost and its price varies strongly through the day. Much of
the planned work (model downloads, embeddings, training, Spark, backups, batch agent runs)
does not need to run immediately.

## Decision
Every workload has a class label `homelab/class`: `critical`, `interactive` or `flexible`.
Only `critical` runs on always-on nodes around the clock; idle nodes are drained and suspended
and woken by Wake-on-LAN on demand; `flexible` jobs are released in the cheapest window before
their deadline, using day-ahead prices from Energi Data Service plus grid tariffs.
Details in `docs/energy.md`.

## Alternatives considered
- Always-on cluster - simplest, highest bill.
- Manual scheduling - forgotten quickly, no measurement.

## Consequences
Need a price fetcher, a batch-release mechanism and a node power manager (phase 7), plus
alerting that knows planned sleep from outages. Interactive requests to a sleeping GPU node
wait ~30-60 s or fall back to the cloud.
