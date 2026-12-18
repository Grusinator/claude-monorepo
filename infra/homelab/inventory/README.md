# Inventory

Source of truth for the machines. **No secrets here.** Read by Ansible (`-i inventory/`)
and by the PXE server on the Pi.

- `bootstrap.yaml` - the Raspberry Pi.
- `nodes/<host>.yaml` - one file per cluster node, normally created by the discovery tool
  (`tools/discovery`) from the facts a laptop reported, then reviewed in a PR.
- Facts as reported by discovery are kept in `../discovery/facts/<host>.json`.
- `group_vars/` - settings per group: `all.yml` (admin user, SSH keys, `lab_subnet`),
  `bootstrap.yml` (the Pi: open ports, `pxe_enabled`), `nodes.yml` (apt cache, Tailscale tag).
  Secrets only in `all.sops.yaml` (SOPS + age). SSH public keys are in `../ssh_keys/`.

## Node variables

| Variable | Meaning |
|----------|---------|
| `mac` | MAC of the NIC the node PXE-boots from (lower case, colons) |
| `roles` | `worker`, `gpu`, `control`, ... (used for k3s roles and labels from phase 3) |
| `install_disk` | disk that a reinstall **wipes**, e.g. `/dev/nvme0n1` |
| `install_generation` | `0` = never install. Bump it (1, 2, ...) to reinstall the node once: the Pi remembers which generation finished, so nothing has to be set back afterwards |
| `ansible_host` | the node's IP, added after its first install (or reserve it in UniFi) |
