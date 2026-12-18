# homelab: on-prem cluster for the farm, the business and the agents

Status: **design phase**. Nothing is built yet. This folder holds the architecture, the
decisions (ADRs) and the way we work; code (Ansible, PXE, Kubernetes manifests) follows
phase by phase, see [TASKS.md](TASKS.md).

## What it is for

A small, growing cluster of machines on the farm's local network that:

1. **Hosts web services** for the farming solution, the wood production and internal tools
   (dev, staging and later production).
2. **Runs local AI models** sized to whatever GPU capacity the cluster has at the time, behind
   one OpenAI-compatible gateway, with the Claude API as the fallback for hard tasks.
3. **Runs AI agents** (Claude Code headless, OpenClaw - formerly Clawdbot/Moltbot - and similar)
   in sandboxes, working on issues, reviews and ops tasks through pull requests.
4. **Hosts our own git forge, CI and chat**: Forgejo for all repos with deploys to the
   cluster, Matrix for chat with people and agents.
5. **Gives a robust software-delivery setup**: CI/CD, automated and human code review,
   quality gates, security scanning, GitOps deploys.
6. **Optimises for electricity prices**: few watts always-on, heavy work moved to cheap hours,
   machines asleep when idle.
7. **Grows without redesign**: start on the laptops and a Raspberry Pi we already have, add nodes by plugging them in and
   PXE-booting; later Kubernetes HA, distributed storage and a Spark cluster.

## Principles

- **Everything as code.** A node is provisioned from the network and configured by Ansible;
  the cluster's contents come from git (GitOps). Click-ops only where no API exists, and then
  written down as a **(you)** step.
- **Cattle, not pets.** Any node can be wiped and re-joined in under 30 minutes, without
  losing data.
- **Secure by default.** Nothing exposed to the internet directly; segmented network;
  least privilege for humans *and* agents; secrets encrypted in git.
- **Watts are a feature.** Every always-on component has a power budget; see
  [docs/energy.md](docs/energy.md).
- **Open source first, then EU.** Where there is a real choice, pick open-source software we
  can run ourselves; for services we must buy, prefer EU providers (data stays under GDPR).
  Exceptions (e.g. the Claude API, GitHub as a backup mirror) are named in an ADR with why.
- **Boring first. Mainstream, well-documented tools over clever ones. Each choice is an ADR
  that can be revisited.
- **Agents propose, humans merge.** Agents work through PRs and never hold production rights.

## Architecture at a glance

```mermaid
flowchart TB
  internet((Internet)) --- ucg[UniFi gateway<br/>firewall, VLANs, DHCP, IDS]
  ts[Tailscale tailnet<br/>remote access] -.- ucg
  ucg --- mgmt[MGMT VLAN<br/>switches, APs, AMT]
  ucg --- lab[LAB VLAN: cluster nodes]
  ucg --- iot[IOT VLAN<br/>Home Assistant devices, FlockFence]
  ucg --- users[USERS / GUEST]

  subgraph lab_net [LAB VLAN]
    boot[bootstrap: Raspberry Pi 3<br/>PXE: dnsmasq proxy-DHCP, iPXE,<br/>discovery, autoinstall, Ansible]
    cp[k3s server<br/>low-watt, always on]
    w1[worker: laptop]
    w2[worker: laptop]
    gpu[GPU worker: GTX 1060 laptop<br/>wake on demand]
  end

  subgraph k8s [k3s cluster - contents from git via Argo CD]
    plat[platform: ingress, cert-manager,<br/>SOPS secrets, storage, monitoring]
    ai[AI: LiteLLM gateway, Ollama/vLLM,<br/>Open WebUI, embeddings]
    agents[agents: CI runners, Claude Code,<br/>OpenClaw sandbox]
    apps[apps: farm, wood, internal tools<br/>dev / staging / prod]
    energy[energy: price fetcher,<br/>batch scheduler, node power manager]
  end

  boot --> cp & w1 & w2 & gpu
  cp & w1 & w2 & gpu --- k8s
  forge[(Forgejo in cluster: code, PRs, CI, registry<br/>GitHub until the move, then mirror)] <--> agents
  forge --> plat
```

## Documents

| Topic | File |
|-------|------|
| Architecture: layers, node roles, workload classes | [docs/architecture.md](docs/architecture.md) |
| Hardware: inventory, roles, what to buy next | [docs/hardware.md](docs/hardware.md) |
| Network: VLANs, IP plan, DNS, remote access | [docs/network.md](docs/network.md) |
| Provisioning: PXE boot + Ansible, node lifecycle | [docs/provisioning.md](docs/provisioning.md) |
| Platform: Kubernetes, GitOps, storage, data, Spark | [docs/platform.md](docs/platform.md) |
| AI platform: local models by GPU size, gateway | [docs/ai-platform.md](docs/ai-platform.md) |
| Agents: roles, sandboxing, how they work | [docs/agents.md](docs/agents.md) |
| CI/CD and code quality | [docs/cicd-quality.md](docs/cicd-quality.md) |
| Observability: metrics, logs, alerts, power | [docs/observability.md](docs/observability.md) |
| Security: threat model and controls | [docs/security.md](docs/security.md) |
| Energy and electricity prices | [docs/energy.md](docs/energy.md) |
| Ways of working: process, changes, incidents | [docs/ways-of-working.md](docs/ways-of-working.md) |
| Architecture decisions | [docs/adr/](docs/adr/README.md) |

## Planned folder layout

Folders appear when their phase starts; until then they are only planned.

```
infra/homelab/
  README.md  CLAUDE.md  TASKS.md
  docs/            design docs, adr/, runbooks/
  inventory/       one file per node: MAC, roles, install disk, install generation (no secrets)
  ssh_keys/        public SSH keys for the admin user
  discovery/facts/ hardware facts reported by discovery, one file per node
  ansible/         playbooks, roles (pxe_server = the PXE/boot server), Molecule tests
  kubernetes/
    bootstrap/     Argo CD install + root app
    platform/      ingress, cert-manager, monitoring, storage, ...
    apps/          one folder per workload, per environment overlay
  tools/           price fetcher, power manager, small helpers (with tests)
```
