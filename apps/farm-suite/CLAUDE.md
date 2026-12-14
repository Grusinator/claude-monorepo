# farm-suite

Software suite to assist a small Danish farm (max ~80 ha cultivated, conventional without spraying,
organic possibly later, often split into narrow strips with different crops,
reduced tillage, possibly some market garden). Old machinery (IH tractor from the 80s).

## Status

Research and specs live here. Each module is its own app in a subfolder with its own `CLAUDE.md`,
Dockerfile and compose.yaml, included from the root `compose.yaml`:

- `markregister/` (port 8001): field register, module 1. Being built.

## Files

- `README.md`: summary and recommendation (what to buy, what to build).
- `research/01-lovgivning.md`: Danish regulation that matters for the farm, 2026-2030.
- `research/02-udstyr-og-software.md`: existing products, prices (RTK, hoes, robots, SEGES).
- `research/03-oekonomi.md`: subsidies, crop economics, payback of digitalisation.
- `research/04-modeller-og-data.md`: yield models and free/open data sources.
- `markregister/`: module 1, see its own `CLAUDE.md`.

Notes are written in Danish. Prices are researched December 2026 and marked with
their uncertainty; verify before buying.
