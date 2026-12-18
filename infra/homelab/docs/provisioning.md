# Provisioning: from bare metal to cluster node

Goal: plug a new machine into a LAB port, register its MAC, power it on, and 30 minutes later
it is a hardened k3s node - with no keyboard or USB stick.

## Flow

```mermaid
sequenceDiagram
  participant N as New node (UEFI)
  participant G as UniFi DHCP
  participant B as Bootstrap node
  participant A as Ansible (on B)
  N->>G: DHCP discover (PXE)
  G-->>N: IP address
  B-->>N: proxy-DHCP: boot iPXE (dnsmasq)
  N->>B: TFTP/HTTP: iPXE binary
  N->>B: HTTP: menu?mac=..  (iPXE script per MAC from inventory)
  N->>B: HTTP: Ubuntu kernel + initrd + autoinstall user-data
  N->>N: unattended install, cloud-init: admin user, SSH key, hostname
  N->>A: first boot: phone home (cloud-init) / A polls inventory
  A->>N: playbook: base, hardening, tailscale, k3s join, role extras (gpu, storage)
  N-->>A: k3s node Ready, labelled per role
```

## Hardware discovery

We do not type in hardware details. An **unknown MAC** never gets an installer; it boots a
small **discovery image** (Alpine Linux in RAM) that does not touch the disk:

1. The machine PXE-boots; iPXE asks the boot server on the Pi `GET /boot?mac=...`. The MAC is not
   in the inventory, so the answer is the discovery image.
2. `collect.py` (in `tools/discovery`, copied into the image) reads `/sys` and `/proc` and runs
   read-only tools: vendor/model/serial and chassis, CPU, installed RAM (`dmidecode`), disks and
   their health (`lsblk`, `smartctl -H`), GPUs (`lspci`), NICs and their Wake-on-LAN support
   (`ethtool`), UEFI/Secure Boot state, battery wear. Format: `tools/discovery/FACTS.md`.
3. It posts the facts as JSON to the Pi (retrying for 5 minutes) and powers off.
4. On the PC, `homelab-discovery propose` turns the facts into `inventory/nodes/<host>.yaml`
   (hostname, roles - `gpu` if an NVIDIA card is found - and the install disk), a copy of the
   facts in `discovery/facts/` and a row in [hardware.md](hardware.md), with warnings (worn
   battery, no Wake-on-LAN, Secure Boot on, failing disk, little RAM). You commit them in a PR.
   Nothing is installed until you set `install_generation` above 0.

Laptops **without wired Ethernet** cannot PXE-boot; for those, an iPXE USB stick + a
USB-Ethernet adapter runs the same flow (the adapter's MAC becomes the node's MAC).

## Components (on the bootstrap node: the Raspberry Pi 3)

| Part | Choice | Why |
|------|--------|-----|
| DHCP for PXE | **dnsmasq in proxy-DHCP mode** | UniFi stays the only DHCP server; all PXE config is in git; only answers PXE clients in the LAB VLAN |
| Boot loader | **iPXE** (`snponly.efi` from the distro package; UEFI and BIOS) | one script asks the boot server per MAC; HTTP is fast |
| OS | **Ubuntu Server 24.04 LTS** with **autoinstall** (cloud-init) | best driver support for laptops and NVIDIA; LTS until 2029; k3s and NVIDIA docs target it |
| Files | nginx serving kernel/initrd/ISO; the boot server (`tools/discovery`, Python stdlib) answers per MAC and renders the autoinstall user-data | decisions are testable code (pytest), not templates |
| Config | **Ansible** (ansible-core + collections pinned in `requirements.yml`) | agentless, readable, the user asked for it |

Alternatives considered (ADR-0002): Talos Linux (immutable, API-only - great for k8s, but
harder for GPU laptops and Ansible-centric workflow), MAAS (heavy), Tinkerbell (k8s-native,
more moving parts), Proxmox (VM layer costs RAM on small laptops; can be added later on a
big node).

## Inventory as the source of truth

`inventory/` (no secrets) drives both PXE and Ansible. One file per node, so the discovery tool
only ever adds files and never rewrites one you edited:

```yaml
# inventory/nodes/lap1.yaml
all:
  children:
    nodes:
      hosts:
        lap1:
          mac: "30:9c:23:11:22:33"
          roles: [worker, gpu]
          install_disk: /dev/nvme0n1   # WIPED by an install
          install_generation: 0        # bump to 1, 2, ... to (re)install once
          ansible_host: 192.168.1.21   # added after the install (or a UniFi reservation)
```

**Install control.** The boot server on the Pi keeps `state.json`: per MAC, the last install
generation that finished, and how many attempts each generation had. On every PXE boot:

| Node | Answer |
|------|--------|
| MAC not in the inventory | discovery image (RAM only) |
| `install_generation: 0`, or that generation already finished | boot the local disk |
| no `install_disk` | boot the local disk (never guess a disk to wipe) |
| newer generation, fewer than 2 attempts | Ubuntu autoinstall (attempt counted) |
| newer generation, 2 failed attempts | boot the local disk, marked failed - bump again to retry |

The installer reports success itself (`POST /installed/<mac>/<generation>` as its last step), so
nothing has to be set back in git afterwards. The autoinstall user-data is only served while an
install of that MAC is running.

## Ansible structure

Ansible runs from WSL on the PC (and in CI). See [the phase 2 runbook](runbooks/phase2-provisioning.md).

```
ansible/
  ansible.cfg  requirements.yml  requirements-dev.txt  .ansible-lint
  playbooks/
    bootstrap.yml         # the Pi: base, tailscale, hardening, monitoring_agent, pxe_server
    node.yml              # nodes: base, tailscale, hardening, monitoring_agent (+ laptop)
  roles/
    base/                 # admin user + keys, sudo, time zone, chrony, apt cache, security upgrades, WoL
    hardening/            # sshd: keys only, no root, AllowUsers; nftables (lab + Tailscale only)
    laptop/               # lid ignored, Wi-Fi/Bluetooth off, battery charge limit
    tailscale/            # apt repo, join with tags (key from SOPS)
    monitoring_agent/     # node_exporter (until the in-cluster DaemonSet takes over)
    pxe_server/           # dnsmasq proxy-DHCP + TFTP, iPXE, nginx, boot server, ISO, Alpine, apt cache
  molecule/
    node/  bootstrap/     # each role runs in a systemd container: converge, idempotence, verify
inventory/
  bootstrap.yaml  nodes/<host>.yaml  group_vars/{all,bootstrap,nodes}.yml  (+ all.sops.yaml)
ssh_keys/                 # public keys for the admin user
```

Later phases add `k3s_server/`, `k3s_agent/`, `nvidia/` and an `upgrade.yml` (rolling: drain,
upgrade, reboot, uncordon, one node at a time).

## Node lifecycle

| Action | How |
|--------|-----|
| Discover | **(you)** cable + power on (PXE) -> discovery -> PR with facts and proposed roles |
| Add | merge the discovery PR, set `install_generation: 1` -> `bootstrap.yml` -> power on -> PXE install -> `node.yml` |
| Reinstall | bump `install_generation` -> `bootstrap.yml` -> reboot via SSH/WoL -> PXE |
| Upgrade OS/k3s | `upgrade.yml` (rolling) or system-upgrade-controller for k3s |
| Retire | drain, delete node, remove from inventory and Tailscale, wipe disk |
| Sleep/wake | owned by the power manager (see [energy.md](energy.md)) |

## Disk encryption

Laptops can be stolen. Proposed: LUKS full-disk encryption unlocked automatically by
**Clevis + Tang** (network-bound: unlocks only when the Tang server on the LAB VLAN is
reachable) with TPM2 as a second option. Decide in phase 2 (adds complexity to autoinstall).
