# 0002. Bare-metal Ubuntu LTS via PXE autoinstall, configured by Ansible

Status: Proposed
Date: 2026-12-18

## Context
Nodes are a mix of laptops, mini PCs and later GPU machines, added over time. Adding one must
need no keyboard, USB stick or manual install. The user wants network boot and Ansible.

## Decision
- PXE/iPXE from a bootstrap node running dnsmasq in **proxy-DHCP** mode (UniFi stays the DHCP
  server), serving **Ubuntu Server 24.04 LTS autoinstall** per MAC from `inventory/hosts.yaml`.
- Install only when the host has `install: true` in the inventory; otherwise boot local disk.
- **Ansible** configures everything after first boot (base, hardening, Tailscale, k3s, GPU drivers).
- No hypervisor layer for now: k3s runs directly on the OS.

## Alternatives considered
- **Talos Linux** - immutable and API-driven, excellent for pure k8s; but no Ansible, harder
  laptop/GPU debugging, steeper learning curve. Reconsider for a dedicated prod cluster.
- **Proxmox VE** - useful VMs and snapshots, but costs RAM on small nodes and adds a layer;
  may be added later on one large node for Windows/legacy VMs.
- **MAAS / Tinkerbell** - capable bare-metal provisioners, but heavy for 2-10 machines.
- **Debian** - lighter, but Ubuntu has better NVIDIA/laptop support and autoinstall.
- UniFi's own DHCP "Network Boot" option instead of proxy-DHCP - simpler but keeps config in
  the UniFi UI rather than git; kept as fallback.

## Consequences
- The bootstrap node is critical for adding/rebuilding nodes; it is backed up and documented.
- Nodes need wired Ethernet and PXE-capable UEFI (or an iPXE USB stick as fallback).
- Ubuntu upgrades are our job (unattended-upgrades + rolling playbook).
