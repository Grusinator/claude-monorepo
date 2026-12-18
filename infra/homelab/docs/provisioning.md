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

## Components (on the bootstrap node)

| Part | Choice | Why |
|------|--------|-----|
| DHCP for PXE | **dnsmasq in proxy-DHCP mode** | UniFi stays the only DHCP server; all PXE config is in git; only answers PXE clients in the LAB VLAN |
| Boot loader | **iPXE** (UEFI, with HTTP) | scripts per MAC, HTTP is fast; netboot.xyz menu as an optional rescue entry |
| OS | **Ubuntu Server 24.04 LTS** with **autoinstall** (cloud-init) | best driver support for laptops and NVIDIA; LTS until 2029; k3s and NVIDIA docs target it |
| Files | nginx serving kernel/initrd/ISO + per-host user-data rendered from inventory | |
| Config | **Ansible** (ansible-core + collections pinned in `requirements.yml`) | agentless, readable, the user asked for it |

Alternatives considered (ADR-0002): Talos Linux (immutable, API-only - great for k8s, but
harder for GPU laptops and Ansible-centric workflow), MAAS (heavy), Tinkerbell (k8s-native,
more moving parts), Proxmox (VM layer costs RAM on small laptops; can be added later on a
big node).

## Inventory as the source of truth

`inventory/hosts.yaml` (no secrets) drives both PXE and Ansible:

```yaml
lap1:
  mac: "aa:bb:cc:dd:ee:01"
  ip: 10.10.20.11
  roles: [bootstrap, worker]
  disk: /dev/nvme0n1        # will be WIPED on PXE install
  install: false            # true only when a reinstall is wanted
```

Safety: a node only gets the install entry when `install: true`; otherwise iPXE boots from
local disk. This prevents a reinstall loop and wiping a machine by accident. After a
successful install the flag is set back (by the playbook, as a commit/PR).

## Ansible structure (planned)

```
ansible/
  ansible.cfg  requirements.yml
  inventory.py            # reads ../inventory/hosts.yaml
  group_vars/all.yml      # non-secret defaults
  group_vars/all.sops.yaml
  playbooks/
    site.yml              # everything, idempotent
    bootstrap.yml         # PXE server
    node.yml              # base + k3s join
    upgrade.yml           # rolling: drain, upgrade, reboot, uncordon, one node at a time
  roles/
    base/                 # users, SSH, sudo, timezone, chrony, unattended-upgrades, fail2ban/none
    hardening/            # devsec.hardening os/ssh, firewall (nftables), auditd
    laptop/               # lid switch, TLP charge limit, disable wifi/bt
    tailscale/
    monitoring_agent/     # node_exporter (until in-cluster DaemonSet takes over)
    k3s_server/  k3s_agent/
    nvidia/               # driver, container toolkit, k3s containerd config
    pxe_server/           # dnsmasq, ipxe, nginx, templates
```

Every role: Molecule test (Docker driver where possible), `ansible-lint` clean, idempotent
(second run reports 0 changes).

## Node lifecycle

| Action | How |
|--------|-----|
| Add | add to inventory (PR) -> **(you)** cable + power on -> PXE -> `node.yml` |
| Reinstall | set `install: true` -> reboot via SSH/WoL -> PXE |
| Upgrade OS/k3s | `upgrade.yml` (rolling) or system-upgrade-controller for k3s |
| Retire | drain, delete node, remove from inventory and Tailscale, wipe disk |
| Sleep/wake | owned by the power manager (see [energy.md](energy.md)) |

## Disk encryption

Laptops can be stolen. Proposed: LUKS full-disk encryption unlocked automatically by
**Clevis + Tang** (network-bound: unlocks only when the Tang server on the LAB VLAN is
reachable) with TPM2 as a second option. Decide in phase 2 (adds complexity to autoinstall).
