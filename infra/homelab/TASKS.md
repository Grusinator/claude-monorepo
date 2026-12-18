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
- Forgejo and Matrix are new to you -> explained in plain words in ADR-0010/0012.
- Round 3, question 1: **yes to Forgejo and Matrix** -> ADR-0010 and ADR-0012 Accepted.
- Round 3, question 2: Norlys charges **hourly prices** -> full effect of cheap-window scheduling.
- Round 3, question 3: **Tailscale for now** -> ADR-0006 Accepted.
- Question 7: the UCG-Max is **not set up**; internet is a **mobile Wi-Fi router** (LAN down).
  Plan: mobile router -> Ethernet -> UCG WAN (docs/network.md, "Internet uplink").

## Open questions (round 3)

Proposed defaults in brackets count only when you say yes.

1. ~~Forgejo and Matrix~~ - answered: yes.
2. ~~Norlys price type~~ - answered: hourly prices.
3. ~~Tailscale or Headscale~~ - answered: Tailscale for now.
4. Off-site backup in the EU, e.g. Hetzner Storage Box (~4 EUR/month for 1 TB)? [yes, phase 4]
5. How many laptops can go into the cluster? (Details come from discovery.)
6. Raspberry Pi 3: model 3B or 3B+? A USB stick to boot it from? [USB stick if available]
7. ~~UCG-Max~~ - answered: not set up yet; will sit behind the mobile router.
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

### Brief (agreed 2026-12-18)

**Goal.** A network core that the cluster can grow on: the UCG-Max behind the ZTE 5G router
with our own UniFi Wi-Fi and all devices behind it, a separate LAB network for the Pi and laptops, names under `lab.wsh-it.dk` with real
certificates, and remote access via Tailscale. Needed before PXE (phase 2). Why now: nothing
else can start without it, and it needs no purchases.

**Behaviour (acceptance criteria).**
1. Given the UCG's WAN port is cabled to the mobile router, when the UCG boots, then it gets a
   WAN address by DHCP and has internet; a reboot of the mobile router restores this without help.
2. Given a PC on UCG port 1 (USERS), when it connects, then it gets an address in 10.10.40.0/24
   and has internet, and can open the UCG's admin page.
3. Given a machine on UCG port 2 (LAB, via a plain switch), when it connects, then it gets an
   address in 10.10.20.0/24 (fixed per MAC for the Pi) and has internet.
3a. Given the UniFi APs broadcast the same SSID/password as the ZTE did, when the ZTE's Wi-Fi
   is turned off, then phones, Sonos, heat pump and Netatmo are back online within 10 minutes
   with addresses in USERS, and Home Assistant shows them as available.
3b. Given Home Assistant and Sonos are both on USERS, when a Sonos plays, then HA updates its
   state within a few seconds (events reach HA).
4. Given a machine on LAB, when it tries the UCG admin page or a USERS address, then it is
   blocked; USERS -> LAB SSH is allowed only from the admin PC (or via Tailscale).
5. Given the Pi runs Tailscale as a subnet router for 10.10.20.0/24, when you are away from home
   on the tailnet, then you can SSH to the Pi and ping LAB machines.
6. Given wsh-it.dk's DNS is hosted at deSEC, when you look up `pi.lab.wsh-it.dk`, then it
   returns the Pi's LAB address; DNSSEC validates.
7. Given a deSEC API token, when a Let's Encrypt **staging** certificate for
   `test.lab.wsh-it.dk` is requested by DNS-01, then it is issued without opening any port.

**Out of scope.** PXE and installing nodes (phase 2), Kubernetes, IoT/GUEST/MGMT VLANs (all
wireless devices go on USERS for now), public exposure, WAN failover (needs fibre), buying
hardware. Bridge mode on the ZTE is optional (step 2 in docs/network.md).

**Edge cases and errors.**
- Mobile internet down: LAN and LAB keep working locally; remote access is lost until it
  returns (accepted).
- Mobile router changes its subnet or our WAN IP: the UCG uses DHCP on WAN, nothing depends on it.
- Data cap: the mobile plan probably has a **~200 GB/month cap** and a mediocre connection.
  The homelab gets a budget of **40 GB/month** until fibre is back (adjustable): every image,
  package and model is downloaded once and cached locally; the UCG's WAN traffic stats are
  checked weekly; no big model downloads before fibre.
- UCG firmware updates: automatic updates **off**; update by hand in a quiet hour after reading
  the release notes.
- A wrong firewall rule locks you out: keep the admin PC on port 1 and the UCG's local
  console as the way back; export a config backup before each change.

**Data.** UCG config backup (contains secrets): exported after each change, kept encrypted
outside git (or SOPS-encrypted in git). DNS records: in deSEC, later managed from git by
external-dns. Tailscale ACL policy: in git (`network/tailscale-acl.hujson`).

**Config and secrets.** UCG **local admin account only, remote management via ui.com off**
(we use Tailscale). deSEC account (you) + API token (SOPS). Tailscale auth key for the Pi (SOPS).

**Interfaces.** UCG ports: WAN = the 2.5 GbE WAN port; port 1 = USERS (native VLAN 40) ->
switch -> APs, desktop/HA; port 2 = LAB (native VLAN 20) -> switch -> Pi, laptops; port 3
spare; port 4 reserved for failover WAN. Home Assistant: new Sonos IP and `advertise_addr`
(change in `services/home-assistant`, its own small task). DNS names under
`lab.wsh-it.dk`. Tailscale tags `tag:bootstrap`, `tag:lab-node`.

**Constraints.** No new hardware (switches with PoE, cables and APs are on hand). Mobile data
~200 GB/month, homelab share 40 GB; slow uplink, so no large transfers over the tailnet. Power: UCG
~10-15 W + Pi ~3 W always on. Mobile data volume. Open source / EU (deSEC).

**Verification.** Screenshots of the UCG network and firewall pages; a reachability matrix
(from USERS, LAB and the tailnet: what answers and what is blocked) recorded in
docs/network.md; `dig pi.lab.wsh-it.dk` and `delv` (DNSSEC) output; cert-manager/lego log of
the staging certificate; `tailscale ping` from outside.

**Questions for this brief.**
- ~~P1a. Router model~~ - ZTE MC888 Pro; bridge mode is supported (two-step plan in docs/network.md).
- ~~P1b. Data plan~~ - probably a 200 GB cap, connection not great -> data budget above.
- ~~P2. Switch and cables~~ - on hand, plus UniFi APs.
- ~~P2a. PoE~~ - yes, the switch has PoE. Exact models are recorded when the UCG adopts them.
- ~~P3. Local account~~ - yes.
- ~~P4. Fibre~~ - answered: fibre will be brought back up later; then fibre = primary WAN,
  mobile = failover on port 4 (docs/network.md).

### Tasks

- [x] Brief agreed (2026-12-18)
- [ ] Runbook with exact steps for the (you) parts: `docs/runbooks/phase1-network.md`
- [ ] **(you)** Cable mobile router -> UCG WAN; set up UCG with a local admin account
- [ ] **(you)** Create USERS (port 1) and LAB (port 2) networks, firewall zones and DHCP per docs/network.md
- [ ] **(you)** Adopt the APs; UniFi Wi-Fi with the ZTE's SSID/password; turn the ZTE's Wi-Fi off
- [ ] Move desktop + Home Assistant to USERS; update Sonos IP / `advertise_addr` in services/home-assistant
- [ ] Optional: ZTE in bridge mode
- [ ] **(you)** Pi on the LAB port with a fixed address; Tailscale subnet router on it
- [ ] **(you)** Cable test laptops to the LAB switch; enable PXE + WoL in their UEFI
- [ ] **(you)** Create a deSEC account, add wsh-it.dk, switch the nameservers at DanDomain to deSEC, enable DNSSEC
- [ ] deSEC API token stored with SOPS
- [ ] `*.lab.wsh-it.dk` records and a test certificate (DNS-01)
- [ ] Tailscale: tags and ACL policy file in git
- [ ] Reachability matrix verified and recorded

- [ ] Later, when fibre is back: fibre on the WAN port, mobile router as failover WAN on port 4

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

- [ ] Find the grid company and its tariff for the address, and Norlys' markup per kWh (bill or eloverblik.dk)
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
