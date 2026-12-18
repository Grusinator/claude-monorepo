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

## Phase 1a - Minimal lab network (now, ~15 min of your time)

Priority (2026-12-18): **the laptop setup comes first**; the full network (phase 1b), DNS move
and Wi-Fi move can wait. Phase 2 only needs this:

- [ ] **(you)** ZTE LAN port -> UCG WAN port; set up the UCG with a **local admin account**,
      ui.com remote access off; keep its default LAN network (no VLANs yet)
- [ ] **(you)** UCG LAN port -> switch -> Raspberry Pi + laptops
- [ ] **(you)** In the UCG: a fixed IP for the Pi (DHCP reservation)

Why this is enough: the UCG's network sits *behind* the ZTE, so the Pi's PXE service can only
ever answer machines plugged into the lab switch. Phones, Sonos, Home Assistant and the desktop
stay on the ZTE's Wi-Fi, untouched. The desktop reaches the Pi through Tailscale.

## Phase 1b - Full network foundation (later, when convenient)

Moves the household behind the UCG, adds VLANs, DNS and certificates. Not needed before
phase 3 (certificates for the cluster's web pages).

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
- Data: assume there is enough mobile data for now (owner, 2026-12-18); we tighten up if it
  becomes a problem. Local caching stays, because it also makes reinstalls faster on the slow link.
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

**Constraints.** No new hardware (switches with PoE, cables and APs are on hand). Slow
mobile uplink, so avoid large transfers over the tailnet. Power: UCG
~10-15 W + Pi ~3 W always on. Open source / EU (deSEC).

**Verification.** Screenshots of the UCG network and firewall pages; a reachability matrix
(from USERS, LAB and the tailnet: what answers and what is blocked) recorded in
docs/network.md; `dig pi.lab.wsh-it.dk` and `delv` (DNSSEC) output; cert-manager/lego log of
the staging certificate; `tailscale ping` from outside.

**Questions for this brief.**
- ~~P1a. Router model~~ - ZTE MC888 Pro; bridge mode is supported (two-step plan in docs/network.md).
- ~~P1b. Data plan~~ - assume enough data for now; connection not great.
- ~~P2. Switch and cables~~ - on hand, plus UniFi APs.
- ~~P2a. PoE~~ - yes, the switch has PoE. Exact models are recorded when the UCG adopts them.
- ~~P3. Local account~~ - yes.
- ~~P4. Fibre~~ - answered: fibre will be brought back up later; then fibre = primary WAN,
  mobile = failover on port 4 (docs/network.md).

### Plan (proposed)

1. **Skeleton**: `inventory/hosts.yaml`, `ansible/` (ansible.cfg, pinned `requirements.yml`,
   inventory plugin reading hosts.yaml), `.sops.yaml`, age key instructions.
2. **Discovery tool first, test-first** (`tools/discovery/`, Python + uv, stdlib only at runtime
   so it runs on the Pi): facts receiver + `discovery-to-inventory` (facts -> inventory entry,
   hostname, roles, hardware.md row; duplicate/unknown MAC handling). pytest written first and
   shown failing.
3. **Discovery image**: Alpine netboot kernel/initramfs + an overlay with the facts script (small,
   runs in RAM).
4. **Ansible `pxe_server` role** (Pi): dnsmasq proxy-DHCP, iPXE from the distro package
   (`snponly.efi` for broad UEFI NIC support), per-MAC iPXE scripts (discovery / install /
   local disk), nginx with the Ubuntu 24.04 ISO and autoinstall user-data per host,
   apt-cacher-ng. Install control by an `install_generation` number per host: the Pi records
   which generation finished, so a reinstall is "bump the number" and nothing must be flipped
   back in git afterwards; 2-failure limit.
5. **Node roles**: `base`, `hardening` (devsec.hardening), `laptop`, `tailscale`,
   `monitoring_agent`; `node` and `bootstrap` playbooks.
6. **CI** (`.github/workflows/homelab.yml`, a shared root folder): yamllint, ansible-lint,
   pytest + ruff, Molecule (Docker) for the roles that can run in a container.
7. **Runbook**: Pi flashing, UEFI settings per laptop, reinstall procedure; then the timed test.

New dependencies (need your OK): ansible-core, ansible-lint, molecule, yamllint;
collections community.general, community.sops, devsec.hardening; pytest + ruff (dev) for the
tool; on the Pi: dnsmasq, nginx, apt-cacher-ng, ipxe, sops, age, tailscale.

Risks: Pi 3 speed (one install at a time); laptop UEFI quirks (USB-Ethernet adapters often cannot
PXE); Ansible does not run natively on Windows, so it runs on the Pi (and in CI); lint/tests in
CI so your PC needs nothing new.

### Tasks

- [x] Brief agreed (2026-12-18)
- [ ] Runbook with exact steps for the (you) parts: `docs/runbooks/phase1-network.md`
- [ ] **(you)** Cable mobile router -> UCG WAN; set up UCG with a local admin account
- [ ] **(you)** Create USERS (port 1) and LAB (port 2) networks, firewall zones and DHCP per docs/network.md
- [ ] **(you)** Adopt the APs; UniFi Wi-Fi with the ZTE's SSID/password; turn the ZTE's Wi-Fi off
- [ ] Move desktop + Home Assistant to USERS; update Sonos IP / `advertise_addr` in services/home-assistant
- [ ] Optional: ZTE in bridge mode
- [ ] **(you)** Create a deSEC account, add wsh-it.dk, switch the nameservers at DanDomain to deSEC, enable DNSSEC
- [ ] deSEC API token stored with SOPS
- [ ] `*.lab.wsh-it.dk` records and a test certificate (DNS-01)
- [ ] Tailscale: tags and ACL policy file in git
- [ ] Reachability matrix verified and recorded

- [ ] Later, when fibre is back: fibre on the WAN port, mobile router as failover WAN on port 4

## Phase 2 - Provisioning (PXE + discovery + Ansible) on the laptops

### Brief (agreed 2026-12-18, with the proposed defaults for Q2-Q7)

**Goal.** Any laptop cabled to the lab switch is discovered automatically and can be
reinstalled as a hardened Ubuntu node, reachable over Tailscale, in under 30 minutes without a
keyboard or USB stick. This is the base for Kubernetes (phase 3). Why now: it is the step you
care about most, and it needs no network changes beyond phase 1a.

**Behaviour (acceptance criteria).**
1. Given a freshly flashed Raspberry Pi, when the `bootstrap` playbook runs, then the Pi serves
   PXE (proxy-DHCP, TFTP, HTTP), the discovery receiver and an apt cache, and is on the tailnet;
   a second run reports 0 changes.
2. Given a laptop whose MAC is unknown, when it PXE-boots, then it runs discovery in RAM, its
   facts (model, CPU, RAM, disks + health, GPU, NICs + Wake-on-LAN, battery) are saved on the
   Pi, and it powers off; its disk is untouched (it still boots its old OS afterwards).
3. Given saved facts, when we run `tools/discovery-to-inventory`, then an entry in
   `inventory/hosts.yaml` and a row in `docs/hardware.md` are proposed with a suggested hostname
   and roles (`gpu` if an NVIDIA card is found), ready to commit in a PR.
4. Given a known laptop with `install: false`, when it PXE-boots, then it boots from its own disk.
5. Given a known laptop with `install: true`, when it PXE-boots, then Ubuntu installs unattended,
   the node reboots, the `node` playbook runs, and the node ends up: admin user with SSH key only
   (no passwords), unattended security upgrades, host firewall on, Tailscale joined with
   `tag:lab-node`, node_exporter running, lid switch ignored, Wi-Fi/Bluetooth off, battery charge
   limit set where the laptop supports it. `install` is set back to `false`.
6. Given an installed node, when the `node` playbook runs again, then it reports 0 changes.
7. Given a node is wiped and reinstalled, then it is back in under 30 minutes; installs after the
   first one take their packages from the Pi's cache.

**Out of scope.** Kubernetes (phase 3), NVIDIA drivers (phase 6), disk encryption (decided
later), Secure Boot, laptops without wired Ethernet (unless a USB adapter PXE-boots), VLANs,
DNS names, automatic PRs from the Pi.

**Edge cases and errors.**
- Install fails midway: the laptop reboots into PXE, `install` is still `true`, so it retries;
  after 2 failed attempts (counted on the Pi) it boots local disk/rescue and we get a log.
- Pi down or unreachable: laptops' PXE times out and they boot from local disk.
- A machine not in the inventory: discovery only - nothing can be wiped by accident.
- USB-Ethernet adapter: the adapter's MAC is what PXE sees; it is recorded as the node's MAC.
- Facts receiver down: discovery retries for 5 minutes, then powers off without saving.
- Swollen/worn battery reported by discovery: flagged in the proposal (take it out).
- Slow uplink: ISO downloaded once to the Pi; packages through the Pi's apt cache.

**Data.** In git: `inventory/hosts.yaml`, discovery facts (`inventory/discovery/<host>.json`),
SSH public keys, SOPS-encrypted secrets. On the Pi (rebuildable): ISO, apt cache, raw facts.
Nothing on the laptops needs backup (they are cattle).

**Config and secrets.** age key for SOPS (on your PC, the Pi and an offline copy - (you));
Tailscale pre-auth key, reusable, tagged `tag:lab-node` / `tag:bootstrap` - (you), stored with
SOPS; your SSH public key.

**Interfaces.** Pi on the lab switch: proxy-DHCP (UDP 67/4011), TFTP (UDP 69), HTTP (80) for
boot files and discovery, apt cache (3142) - lab network only, plus SSH over Tailscale.
Ansible runs on the Pi; you and Claude edit in the repo on your PC and push.

**Constraints.** Pi 3: 1 GB RAM, 100 Mbit - fine for a handful of nodes, one install at a time.
No new hardware except a USB stick for the Pi (Q2). Laptops: wired
Ethernet, PXE enabled in UEFI.

**Verification.** `ansible-lint` + `yamllint` clean; idempotence runs (0 changes) shown;
Molecule tests for the roles that can run in a container, in CI on GitHub-hosted runners (no
mobile data used); `pytest` for the discovery tool; a timed reinstall of one laptop with the
boot log and `tailscale status`; photo/screenshot of the discovery result.

**Questions for this brief.**
- Q1. How many laptops, roughly? - open, not blocking: discovery will tell.
- ~~Q2.~~ (yes to the default) Raspberry Pi 3: model 3B or 3B+? Do you have a USB stick of 32 GB or more for it?
  [run the Pi from the USB stick]
- ~~Q3.~~ (yes to the default) Ubuntu **24.04 LTS** or **26.04 LTS**? [24.04: proven with the GTX 1060's 580 driver,
  supported to 2029; move to 26.04 later]
- ~~Q4.~~ (yes to the default) Secure Boot off on the laptops for now? [yes - iPXE is not Secure Boot-signed; revisit
  with disk encryption]
- ~~Q5.~~ (yes to the default) Discovery result: the Pi saves the facts and **we commit them from your PC**, so the Pi
  needs no GitHub token? [yes]
- ~~Q6.~~ (yes to the default) Admin user on the nodes: name, and which SSH public key? [user `ops`, your existing key]
- ~~Q7.~~ (yes to the default) Phase 1a (UCG behind the ZTE with its default network as the lab network) - OK? [yes]

### Tasks

- [x] Brief agreed (2026-12-18)
- [x] Plan approved (2026-12-18; no hypervisor, see ADR-0002)
- [x] Skeleton: `inventory/` (one file per node), `ansible/ansible.cfg`
- [x] Discovery tool: tests reviewed (2026-12-18); receiver + `homelab-discovery propose` implemented
- [x] Boot server (`tools/discovery`: `boot.py`, `server.py`): per-MAC decision discovery / install /
      local disk, `install_generation` + 2-attempt limit, autoinstall user-data only while installing
      (tests written first, not reviewed separately - you said "kør videre")
- [x] Facts collector `collect.py` for the discovery image (tests with a fake /sys and captured tool output)
- [x] Ansible roles `base`, `hardening`, `laptop`, `tailscale`, `monitoring_agent`, `pxe_server`;
      playbooks `bootstrap.yml` and `node.yml`; `requirements.yml` / `requirements-dev.txt` pinned
- [x] Molecule `node` (Ubuntu 24.04) and `bootstrap` (Debian 12, PXE on) pass: converge, idempotence
      (0 changes), verify. yamllint + ansible-lint (production profile) clean. 71 pytest tests pass.
- [ ] CI: `.github/workflows/homelab.yml` (pytest + ruff, yamllint + ansible-lint, Molecule matrix) is
      written but **not pushed**: GitHub refuses workflow files without the `workflow` scope.
      **(you)** run `gh auth refresh -h github.com -s workflow`, then Claude pushes it
- [x] Runbook: [docs/runbooks/phase2-provisioning.md](docs/runbooks/phase2-provisioning.md)
- [ ] **(you)** Phase 1a done (UCG behind the ZTE, switch, Pi with fixed IP); tell me the LAN subnet
- [ ] **(you)** Flash the Pi (runbook step 1); set `ansible_host` and `lab_subnet` (step 2)
- [ ] **(you)** Tailscale tags + auth key; age key; `all.sops.yaml` (runbook step 4) - can come later
- [ ] Run `bootstrap.yml` against the real Pi (dry run first), then with `pxe_enabled: true`
- [ ] **(you)** In each laptop's UEFI: network boot first, Secure Boot off, Wake-on-LAN on
- [ ] Discover the laptops; commit node files from `homelab-discovery propose --write`
- [ ] Wipe-and-reinstall test on one laptop in < 30 min (time it; boot log + `tailscale status`)
- [ ] CI run on GitHub green (first run after the workflow file is pushed)

### Status and decisions made while building (2026-12-18, for your review)

Decided by Claude, as small defaults (say if you want any of them changed):

1. **Ansible runs from WSL on your PC**, not on the Pi (the plan said the Pi). Your WSL Ubuntu
   already has Docker, so Molecule runs there too; the Pi needs no repo or GitHub token.
2. **Boot decisions are Python code** (`boot.py`, standard library) instead of per-host iPXE
   templates: one small service on the Pi, behind nginx, and every safety rule has a test.
3. **Own SSH and firewall settings instead of `devsec.hardening`**: a short sshd drop-in (keys
   only, no root, `AllowUsers ops`) and an nftables table that only allows the lab network and
   Tailscale. devsec's OS hardening changes kernel modules and sysctls that can clash with k3s;
   we can add it in phase 3 with a test. One collection fewer to pin.
4. **Admin key**: your WSL key `~/.ssh/id_rsa.pub` (RSA 3072) is in `ssh_keys/ops-pc.pub`.
   Keys not in `ssh_keys/` are removed from `ops` on every run. An ed25519 key would be better.
5. **Versions pinned**: Ubuntu 24.04.5 (SHA256 from releases.ubuntu.com), Alpine 3.25.1 netboot,
   ansible-core 2.21.7, ansible-lint 26.11.1, molecule 26.12.0, collections ansible.posix 2.2.2,
   ansible.utils 6.1.1, community.sops 2.5.2 (newest on 2026-12-18).
6. **Node IP addresses** come from the UCG's DHCP. After the first install the IP goes in the
   node file as `ansible_host` (or a UniFi reservation). DNS names come with phase 1b.
7. **The node playbook is run by hand** after an install (runbook step 8), not triggered
   automatically. Automating it needs either a repo checkout on the Pi or a callback; later.
8. `wol` in the facts means the modes the NIC **supports** (FACTS.md updated).

Not tested yet (needs the real Pi and a laptop) - most likely places for trouble:

- **dnsmasq proxy-DHCP with the UCG and real UEFI firmware.** Config follows the documented
  pattern (BC_EFI and X86-64_EFI, `snponly.efi`, user class iPXE); the container test only proves
  it starts and parses.
- **Alpine netboot + the overlay** (`apkovl`) starting the collector and getting network.
- **Ubuntu installer loading the whole ISO into RAM** (`url=`): laptops with < 8 GB RAM may fail.
- **Pi 3 speed**: ~3 GB ISO per install over 100 Mbit ~ 5 minutes.
- The Tailscale join (no auth key yet), the battery limit and Wake-on-LAN on real laptops.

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
