# homelab

You are working on **homelab**: the infrastructure for the farm's on-prem cluster
(network, PXE provisioning, Ansible, Kubernetes, AI serving, agents, monitoring, energy).
Repo-wide rules are in the root `CLAUDE.md`; this file adds what is special here.
Start with [README.md](README.md), then the doc for the area you touch, then [TASKS.md](TASKS.md).

## Status

Design phase. Do not write Ansible, manifests or scripts until the phase in `TASKS.md` is
started and its open questions are answered.

## Rules that matter most here

- **Infrastructure touches real machines and the real network.** Before anything that can
  cut connectivity, wipe a disk or reboot a node (firewall/VLAN changes, PXE on a network
  with existing machines, `ansible-playbook` against non-test hosts), state what will happen
  and get an explicit yes. Never run PXE/proxy-DHCP on the user's main LAN outside the LAB VLAN.
- **Dry run first.** Ansible: `--check --diff` and show the output before a real run.
  Kubernetes: `kubectl diff` / Argo CD diff. Never `kubectl apply` by hand to a GitOps-managed
  namespace; change git instead.
- **Decisions go in ADRs** (`docs/adr/`). Changing a decision means a new ADR that supersedes
  the old one, not editing history.
- **Secrets**: only SOPS-encrypted files (`*.sops.yaml`) in git. Never print decrypted values.
  Never put a secret in an Ansible var file, a manifest or a commit message in clear text.
- **Router, UniFi console, BIOS/UEFI settings, physical cabling, accounts and 2FA** are
  **(you)** steps. Write precise instructions; do not try to automate the UniFi UI.
- **Agents never get production credentials.** See [docs/agents.md](docs/agents.md).
- **Power budget**: anything always-on must state its expected watts in its PR.
- Keep the hardware inventory ([docs/hardware.md](docs/hardware.md)) and IP plan
  ([docs/network.md](docs/network.md)) current; they are the only record of the physical setup.

## Verification (what "prove it" means here)

Infra has few unit tests, so every change shows evidence from the list that applies:

| Change | Evidence |
|--------|----------|
| Ansible | `ansible-lint`, `yamllint`, `--check --diff` output; Molecule test for new roles |
| Kubernetes manifests | `kubeconform`, `kustomize build`/`helm template`, Argo CD diff, then app Healthy/Synced |
| PXE / provisioning | a node reinstalled from scratch, with boot log or screenshot |
| Tools (Python) | `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .` |
| Network | before/after reachability matrix (which VLAN can reach what) |
| Anything always-on | measured or estimated watts |

## Commands

None yet. They are added here as each phase lands.
