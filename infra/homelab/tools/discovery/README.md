# homelab-discovery

The code side of PXE provisioning (see `../../docs/provisioning.md`). Three parts:

| Part | Runs on | Module | Dependencies |
|------|---------|--------|--------------|
| **Collector** | the laptop, inside the discovery image (Alpine in RAM) | `collect.py` (copied on its own) | Python stdlib |
| **Boot server**: facts receiver + PXE decisions + autoinstall | the Pi (`homelab-boot.service`, behind nginx) | `server.py`, `receiver.py`, `boot.py` | Python stdlib |
| **Proposal**: facts -> node file, facts copy, hardware.md row | your PC | `homelab-discovery propose` (`cli.py`, `proposal.py`) | PyYAML |

Boot server endpoints: `GET /boot?mac=` (iPXE script: discovery, install or local disk),
`POST /facts`, `GET /autoinstall/<mac>/user-data|meta-data|vendor-data` (only while that machine
is being installed), `POST /installed/<mac>/<generation>`, `GET /health`.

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
# the collector on any Linux machine, print only (nothing is sent)
python3 src/homelab_discovery/collect.py --print
```

Known MACs are reported as `known` and never proposed again; an existing node file is never
overwritten. The boot server is installed and started by the `pxe_server` Ansible role.
