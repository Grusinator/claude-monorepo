# 0001. Record architecture decisions

Status: Accepted
Date: 2026-12-18

## Context
The homelab will be built over months by a human and several agents. Without a record,
decisions get re-debated or silently reversed, and agents cannot tell why things are as they are.

## Decision
Record each significant decision as a short ADR in `docs/adr/`, in the same PR as the change.

## Alternatives considered
- Decisions only in PR descriptions - hard to find later.
- A wiki - drifts from the code; agents cannot read it in the repo.

## Consequences
A little writing per decision; agents and future-you can follow the reasoning.
