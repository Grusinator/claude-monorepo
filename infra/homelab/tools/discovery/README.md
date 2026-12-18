# homelab-discovery

Two small pieces of the hardware discovery flow (see `../../docs/provisioning.md`):

- **Receiver** (`homelab_discovery.receiver`, Python standard library only, runs on the Pi):
  accepts `POST /facts` from a laptop running the discovery image and stores the facts as
  `<mac>.json`. `GET /health` for monitoring.
- **Proposal** (`homelab-discovery propose`, run on your PC after copying the facts from the
  Pi): turns facts into a node file `inventory/nodes/<host>.yaml`, a copy of the facts in
  `discovery/facts/<host>.json`, and a row in `docs/hardware.md`. Dry run by default;
  `--write` writes the files, which you then commit in a PR.

The facts format is described in [FACTS.md](FACTS.md); example files are in `tests/fixtures/`.

## Commands (from this folder)

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
# dry run: show what would be added
uv run homelab-discovery propose --facts <dir> --inventory ../../inventory --hardware-md ../../docs/hardware.md
# write node files, facts copies and hardware.md rows (then commit in a PR)
uv run homelab-discovery propose --facts <dir> --inventory ../../inventory --hardware-md ../../docs/hardware.md --facts-store ../../discovery/facts --write
# receiver (on the Pi; installed by the bootstrap playbook)
python -m homelab_discovery.cli serve --dir /srv/discovery/incoming --port 8081
```

Known MACs are reported as `known` and never proposed again; an existing node file is never
overwritten.
