# homelab tasks

Tick `[x]` only when the work is in the repo (or, for **(you)** steps, done and recorded).
Each phase gets a full brief (root `CLAUDE.md`, "Feature intake") before it starts.

## Answers so far (2026-12-18)

- Gateway: **UniFi Cloud Gateway Max** (fairly sure). No managed switch mentioned.
- Always-on small machine: a **Raspberry Pi 3** -> bootstrap node.
- Laptops: several; some have wired Ethernet, not all. One has a **GTX 1060** -> first GPU node.
- No new hardware if we can avoid it -> stage 1 runs on what exists (docs/hardware.md).
- Price area **DK1** (West Denmark). No solar yet; planned later.
- Nothing is in real production yet -> we may experiment; ADR-0009 revised.
- Repos (this one and the others) move to an **internal forge** with deploys to the cluster ->
  proposal: Forgejo (ADR-0010).
- Domain **wsh-it.dk** -> internal `lab.wsh-it.dk`, public `<app>.wsh-it.dk` if needed (ADR-0011).
- Self-hosted chat, open source / ethical -> proposal: Matrix (ADR-0012).
- Hardware details are collected automatically by PXE discovery, not typed in (docs/provisioning.md).

Round 2 (2026-12-18):

- The GTX 1060 laptop is an **old gaming laptop** -> dedicated cluster node.
- DNS for wsh-it.dk is at **DanDomain**; nothing runs on the domain -> safe to move DNS hosting.
- Electricity: **Norlys, variable price** (DK1).
- Chat: **only you for now**, maybe more people later.
- Repos to move: for now only **claude-monorepo**.
- **Prefer open source, else EU**, wherever there is a real choice (new principle in README).
- Forgejo and Matrix are new to you -> explained in plain words in ADR-0010/0012; decision pending.

## Open questions (round 3)

Proposed defaults in brackets count only when you say yes.

1. Forgejo as the internal git server (ADR-0010) and Matrix for chat (ADR-0012) - OK, now that
   they are explained? [yes to both]
2. Norlys "variabel pris": is it a **price per month** or a **price per hour** (spot)? It says
   on the bill or in the Norlys app. With a monthly price, only the grid tariff varies over the
   day, so shifting work saves less (see docs/energy.md). [check the bill]
3. Remote access: keep **Tailscale** (already in use; open-source clients, but the
   coordination server is a US service) or move to **Headscale** (open-source, self-hosted
   coordination server; needs a small EU VPS to be reachable from outside)?
   [keep Tailscale now, Headscale later if wanted]
4. Off-site backup in the EU, e.g. Hetzner Storage Box (~4 EUR/month for 1 TB)? [yes, phase 4]
5. How many laptops can go into the cluster? (Details come from discovery.)
6. Raspberry Pi 3: model 3B or 3B+? A USB stick to boot it from? [USB stick if available]
7. Is the UCG-Max the router for today's 192.168.32.0/24 LAN, with a free LAN port? [yes]
8. Where will the machines stand, and is the heat useful there in winter?
9. Internet: type and speed?
10. Which AI uses come first: coding agents, RAG over farm documents, vision (wood, animals),
    voice notes, data analysis?
11. Which agents first: Claude Code on issues/PRs, OpenClaw (yes/no)?
12. Will personal or customer data be stored (GDPR)?
13. Claude subscription/API key for agents, and a monthly spend cap?
14. Alerts: ntfy push + a Matrix room OK? Quiet hours? [yes; quiet 22-07 except critical]

## Phase 0 - Design (this PR)

- [x] Architecture, design docs, ADRs and ways of working in `infra/homelab/`
- [x] **(you)** Answer round 1 of the open questions
- [x] **(you)** Answer round 2
- [ ] **(you)** Answer round 3
- [ ] Update docs/ADRs with the answers; mark ADRs Accepted

## Phase 1 - Network foundation

- [ ] Brief agreed and written here
- [ ] **(you)** Create the LAB VLAN on a free UCG-Max port, firewall zones and DHCP per docs/network.md
- [ ] **(you)** Cable test laptops to a LAB port; enable PXE + WoL in their UEFI
- [ ] **(you)** Create a deSEC account, add wsh-it.dk, switch the nameservers at DanDomain to deSEC, enable DNSSEC
- [ ] deSEC API token stored with SOPS
- [ ] `*.lab.wsh-it.dk` records and a test certificate (DNS-01)
- [ ] Tailscale: tags and ACL policy file in git
- [ ] Reachability matrix verified and recorded

## Phase 2 - Provisioning (PXE + discovery + Ansible) on the laptops

- [ ] Brief agreed
- [ ] `inventory/hosts.yaml` with MAC, hostname, role
- [ ] Raspberry Pi 3 set up as bootstrap node (by Ansible from your PC)
- [ ] Bootstrap node: dnsmasq proxy-DHCP + TFTP/HTTP, iPXE menu, Ubuntu 24.04 autoinstall
- [ ] Hardware discovery: RAM-only image, facts receiver, PR with inventory + hardware.md rows
- [ ] Ansible `base` role: users, SSH keys, hardening, unattended-upgrades, Tailscale, node_exporter, laptop tweaks
- [ ] Molecule/CI for Ansible roles; `ansible-lint` in CI
- [ ] Wipe-and-reinstall test on the laptops in < 30 min, documented in a runbook

## Phase 3 - Kubernetes base

- [ ] k3s server + agent via Ansible; kubeconfig via Tailscale only
- [ ] Argo CD bootstrap, app-of-apps from `kubernetes/`
- [ ] SOPS + age (KSOPS or helm-secrets) for cluster secrets
- [ ] Ingress (Traefik), cert-manager with DNS-01, internal DNS records
- [ ] Storage: local-path; backups with Velero/restic to off-site
- [ ] Pod Security Standards, default-deny NetworkPolicies, Kyverno baseline
- [ ] First app moved from Compose (e.g. demo-api, then markregister), Compose kept as fallback (ADR-0009)

## Phase 4 - Observability and backups

- [ ] kube-prometheus-stack, Loki + Alloy, dashboards as code
- [ ] Power metrics per node (smart plugs) and Kepler estimates
- [ ] Alertmanager -> phone; dead-man's switch outside the cluster
- [ ] Uptime checks from outside the cluster
- [ ] Restore test of a backup, documented

## Phase 5 - CI/CD, quality and agents

- [ ] Forgejo in the cluster (PostgreSQL via CloudNativePG, backups), push mirrors to GitHub
- [ ] Move this repo, then the other repos; Argo CD reads from Forgejo
- [ ] Forgejo runners, ephemeral, rootless BuildKit
- [ ] Matrix (Continuwuity) + Element, rooms for alerts and agents; ntfy for push
- [ ] Reusable workflows: lint, test, SAST, secrets scan, image build, Trivy, SBOM, cosign
- [ ] Quality dashboard (SonarQube Community Build) with gates on new code
- [ ] Renovate for dependencies, images and Helm charts
- [ ] Claude code review on PRs (Forgejo Actions job); Claude Code agent on labelled issues
- [ ] Branch protection and CODEOWNERS on `main`

## Phase 6 - AI platform

- [ ] GPU node: GTX 1060 laptop (NVIDIA 580 driver branch + container toolkit via Ansible, device plugin)
- [ ] Ollama (first) behind LiteLLM gateway with per-client keys and budgets
- [ ] Open WebUI for chat; embeddings + vector store for RAG
- [ ] Model catalogue matched to available VRAM, documented
- [ ] OpenClaw in a sandboxed namespace, if wanted (question 15)

## Phase 7 - Energy-aware operation

- [ ] Find the grid company and its tariff for the address (bill or eloverblik.dk)
- [ ] Price fetcher (Energi Data Service day-ahead + tariffs) exporting metrics
- [ ] Batch scheduling into cheap windows (KEDA/CronJobs driven by price signal)
- [ ] Node power manager: drain + suspend idle nodes, Wake-on-LAN on demand
- [ ] Monthly energy and cost report

## Phase 8 - Data platform

- [ ] S3-compatible object storage (Garage or SeaweedFS)
- [ ] PostgreSQL via CloudNativePG with backups to object storage
- [ ] Spark Operator; a first job on farm data
- [ ] Workflow orchestration (Dagster or Airflow) if needed

## Phase 9 - Production hardening

- [ ] 3 control-plane nodes (embedded etcd), Longhorn replicated storage
- [ ] Off-site backups (3-2-1) and a full disaster-recovery drill
- [ ] Apps that go into real production get tested backups, alerts and DR first
- [ ] Public exposure, if needed, via Cloudflare Tunnel + WAF; security review first
