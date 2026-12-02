# farm-suite

Software suite to assist a small Danish farm (max ~80 ha cultivated, organic focus,
reduced tillage, possibly some market garden). Old machinery (IH tractor from the 80s).

## Status

**Research phase, no code yet.** No Dockerfile, compose.yaml or port is assigned.
When the first service is built, follow the root CLAUDE.md rules (port in 8000-8099,
`/health` endpoint, `.env.example`, non-root container) and add it to the root `compose.yaml`.

## Files

- `README.md`: summary and recommendation (what to buy, what to build).
- `research/01-lovgivning.md`: Danish regulation that matters for the farm, 2026-2030.
- `research/02-udstyr-og-software.md`: existing products, prices (RTK, hoes, robots, SEGES).
- `research/03-oekonomi.md`: subsidies, crop economics, payback of digitalisation.
- `research/04-modeller-og-data.md`: yield models and free/open data sources.
- `markregister/README.md`: product description, scope and proposed architecture of module 1 (field register).
- `markregister/tasks.md`: backlog (epics, tasks, testable acceptance criteria, milestones).

Notes are written in Danish. Prices are researched December 2026 and marked with
their uncertainty; verify before buying.
