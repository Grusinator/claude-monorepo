# Architecture

## Layers

| # | Layer | What | Tools (see ADRs) |
|---|-------|------|------------------|
| 1 | Site | power, UPS, cooling, cabling, internet | **(you)**; smart plugs for metering |
| 2 | Network | gateway, VLANs, firewall, DHCP, DNS, remote access | UniFi gateway, Tailscale |
| 3 | Provisioning | bare metal -> installed Linux | PXE/iPXE, dnsmasq proxy-DHCP, Ubuntu autoinstall |
| 4 | Configuration | OS hardening, users, drivers, k3s install | Ansible |
| 5 | Cluster | scheduling, networking, storage | k3s (containerd, Flannel/Traefik), local-path -> Longhorn |
| 6 | Platform services | GitOps, secrets, ingress, certs, policy, monitoring | Argo CD, SOPS, cert-manager, Kyverno, Prometheus/Grafana/Loki |
| 7 | Shared services | AI gateway and models, CI runners, databases, object storage | LiteLLM, Ollama/vLLM, ARC, CloudNativePG, Garage |
| 8 | Workloads | farm app, wood production tools, internal tools, agents, Spark jobs | per app, deployed from git |

Layers 3-4 are owned by Ansible (push from the bootstrap node or CI). Layers 6-8 are owned by
Argo CD (pull from git). The boundary is: **Ansible makes a node a healthy k3s member; Argo CD
decides what runs on it.**

## Node roles

A node can hold several roles. Roles are Ansible groups and Kubernetes node labels/taints.

| Role | Purpose | Always on? | Placement rule |
|------|---------|------------|----------------|
| `bootstrap` | PXE server, hardware discovery, Ansible control node, Tang, uptime checks | yes | the Raspberry Pi 3; outside k3s so it can rebuild the cluster |
| `control` | k3s server (API, embedded etcd/SQLite) | yes | low-watt; 1 now, 3 for HA later |
| `worker` | general workloads | at least one yes | laptops, mini PCs |
| `gpu` | AI inference/training | no - wake on demand | tainted `gpu=true:NoSchedule`; only GPU workloads tolerate it |
| `storage` | disks for Longhorn/object storage | yes (later) | nodes with SSD/HDD space |
| `batch` | Spark, CI heavy builds, embeddings | no | label; scheduled into cheap power windows |

## Workload classes

Every workload declares one class (a label `homelab/class`). The class decides where it runs,
when, and how it is allowed to consume power. See [energy.md](energy.md).

| Class | Examples | Runs | Power rule |
|-------|----------|------|------------|
| `critical` | DNS, Argo CD, monitoring, prod farm services | always, on always-on nodes | must fit the always-on budget |
| `interactive` | chat UI, LLM on request, dev environments, CI for PRs | when someone uses it | may wake a node; scale to zero after idle |
| `flexible` | model downloads, embeddings, backups, Spark, fine-tuning, nightly builds | within a deadline | waits for cheap hours unless the deadline is near |

## Environments

- `dev` - agents and developers deploy freely (from feature branches or `main`).
- `staging` - deployed from `main` automatically; mirrors prod config with fake data.
- `prod` - deployed by promoting a tested image tag via PR. Nothing is in real production
  yet, so `prod` is a rehearsal until an app goes live (ADR-0009).

Environments are namespaces (`<app>-dev`, `<app>-staging`, `<app>-prod`) in one cluster,
separated by NetworkPolicies and RBAC. A separate prod cluster is an option once there is
enough hardware (would be a new ADR).

## Growth path

| Stage | Hardware | What it can do |
|-------|----------|----------------|
| 1. Test (now, no purchases) | Raspberry Pi 3 (bootstrap) + laptops, one with a GTX 1060 | learn PXE/Ansible/k3s, dev/staging, Forgejo, chat, small models (up to ~7-8B) on the GTX 1060 |
| 2. Useful | + low-watt always-on mini PC + 1 GPU box | always-on platform, real local LLMs, agents |
| 3. Resilient | 3 control nodes, shared storage, UPS | survive a node loss; host production |
| 4. Data | + storage nodes, more RAM | object storage, Spark, larger models |

The design does not change between stages; only the inventory grows.

## What stays outside the cluster

- **The UniFi gateway** (network must work when the cluster is down).
- **The bootstrap node** - the Raspberry Pi 3 (must be able to rebuild the cluster).
- **Home Assistant** on the main desktop for now; apps move when the cluster is ready (ADR-0009).
- **A git mirror on GitHub** (bootstrap source if the cluster and Forgejo are lost, ADR-0010).
- **A dead-man's switch / uptime check** (something outside must notice the cluster is down).
