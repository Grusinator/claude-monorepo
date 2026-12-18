# homelab tasks

Tick `[x]` only when the work is in the repo (or, for **(you)** steps, done and recorded).
Each phase gets a full brief (root `CLAUDE.md`, "Feature intake") before it starts.

## Open questions (answer before phase 1)

Grouped and numbered so they are easy to answer. Proposed defaults are in brackets; a default
only counts when you have said yes to it.

**A. Hardware**
1. Which UniFi devices do you have, exactly? Is the "something Max" a **UniFi Cloud Gateway
   Max (UCG-Max)**? Any UniFi switch (managed, PoE?) and access points? [assumed UCG-Max]
2. The two test laptops: make/model, CPU, RAM, disk, GPU (if any), wired Ethernet port or
   USB-C/USB adapter? Does the UEFI support PXE/HTTP boot and Wake-on-LAN?
3. Your main desktop (runs Home Assistant and markregister today): CPU, RAM, GPU model and VRAM?
   Should it ever join the cluster (e.g. as a GPU node at night)? [no, keep separate for now]
4. Any spare small machine (Raspberry Pi, NUC, mini PC) for the always-on bootstrap/control node?
5. Budget and timing for buying hardware in the next 6-12 months?

**B. Site and power**
6. Price area: DK1 (Jutland/Funen) or DK2 (Zealand)? Grid company (for tariffs)?
7. Variable (spot) or fixed electricity contract? Does the company pay it (VAT, possible tax
   refunds - ask your accountant)?
8. Solar panels, battery or other own production on the property?
9. Where will machines stand (office, barn, technical room)? Temperature, dust, humidity?
   Could waste heat be useful (workshop, greenhouse, drying wood)?
10. Internet: type and speed (fibre, 5G, ...)? Is a fallback line wanted?
11. UPS wanted for the always-on part? [yes, small UPS for gateway + control node + switch]

**C. Workloads**
12. Which services must run first? (markregister? the farming solution? Home Assistant stays
    where it is?) [first: internal tools + dev/staging; HA and production stay on current
    machines until phase 9]
13. Will anything be reachable from the internet (customers, partners, field devices)?
    [no public exposure until phase 9; Tailscale for staff]
14. Which AI uses matter most: coding agents, chat/RAG over farm documents, vision (wood
    grading, animal monitoring), speech, data analysis?
15. Which agents do you want first: Claude Code on GitHub issues/PRs, OpenClaw as a personal
    assistant on WhatsApp/Telegram/Slack, something else?
16. Personal or customer data that will be stored (GDPR)? Any requirements from partners?

**D. Accounts and ways of working**
17. GitHub: is the repo private? Plan (Free/Team)? OK to use GitHub Actions + self-hosted runners?
18. A domain name for internal hostnames and certificates (e.g. `lab.<yourdomain>.dk`)?
19. Claude subscription/API key for agents, and a monthly spend cap? [cap per agent in LiteLLM]
20. Who else will work on this (people, access levels)?
21. How should alerts reach you: phone push (ntfy), email, Telegram? Quiet hours?

## Phase 0 - Design (this PR)

- [x] Architecture, design docs, ADRs and ways of working in `infra/homelab/`
- [ ] **(you)** Answer the open questions above
- [ ] Update docs/ADRs with the answers; mark ADRs Accepted

## Phase 1 - Network foundation

- [ ] Brief agreed and written here
- [ ] **(you)** Create VLANs, firewall zones and DHCP scopes in UniFi per docs/network.md
- [ ] **(you)** Cable test laptops to a LAB port; enable PXE + WoL in their UEFI
- [ ] Internal DNS plan and domain decided
- [ ] Tailscale: tags and ACL policy file in git
- [ ] Reachability matrix verified and recorded

## Phase 2 - Provisioning (PXE + Ansible) on the two laptops

- [ ] Brief agreed
- [ ] `inventory/hosts.yaml` with MAC, hostname, role
- [ ] Bootstrap node: dnsmasq proxy-DHCP + TFTP/HTTP, iPXE menu, Ubuntu 24.04 autoinstall
- [ ] Ansible `base` role: users, SSH keys, hardening, unattended-upgrades, Tailscale, node_exporter, laptop tweaks
- [ ] Molecule/CI for Ansible roles; `ansible-lint` in CI
- [ ] Wipe-and-reinstall test on both laptops in < 30 min, documented in a runbook

## Phase 3 - Kubernetes base

- [ ] k3s server + agent via Ansible; kubeconfig via Tailscale only
- [ ] Argo CD bootstrap, app-of-apps from `kubernetes/`
- [ ] SOPS + age (KSOPS or helm-secrets) for cluster secrets
- [ ] Ingress (Traefik), cert-manager with DNS-01, internal DNS records
- [ ] Storage: local-path; backups with Velero/restic to off-site
- [ ] Pod Security Standards, default-deny NetworkPolicies, Kyverno baseline

## Phase 4 - Observability and backups

- [ ] kube-prometheus-stack, Loki + Alloy, dashboards as code
- [ ] Power metrics per node (smart plugs) and Kepler estimates
- [ ] Alertmanager -> phone; dead-man's switch outside the cluster
- [ ] Uptime checks from outside the cluster
- [ ] Restore test of a backup, documented

## Phase 5 - CI/CD, quality and agents

- [ ] Actions Runner Controller with ephemeral runners in their own namespace
- [ ] Reusable workflows: lint, test, SAST, secrets scan, image build, Trivy, SBOM, cosign
- [ ] Quality dashboard (SonarQube Community Build) with gates on new code
- [ ] Renovate for dependencies, images and Helm charts
- [ ] Claude code review on PRs; Claude Code agent on labelled issues
- [ ] Branch protection and CODEOWNERS on `main`

## Phase 6 - AI platform

- [ ] GPU node (NVIDIA driver + container toolkit via Ansible, device plugin)
- [ ] Ollama (first) behind LiteLLM gateway with per-client keys and budgets
- [ ] Open WebUI for chat; embeddings + vector store for RAG
- [ ] Model catalogue matched to available VRAM, documented
- [ ] OpenClaw in a sandboxed namespace, if wanted (question 15)

## Phase 7 - Energy-aware operation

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
- [ ] Move production services (farm app, maybe Home Assistant) onto the cluster
- [ ] Public exposure, if needed, via Cloudflare Tunnel + WAF; security review first
