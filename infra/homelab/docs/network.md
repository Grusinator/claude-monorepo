# Network

## VLANs and subnets (proposed)

The current LAN (192.168.32.0/24, see `services/home-assistant/CLAUDE.md`) stays as it is
until phase 1 is planned in detail; moving devices is a **(you)** step done in a quiet hour.

| VLAN | ID | Subnet | Who | DHCP |
|------|----|--------|-----|------|
| MGMT | 10 | 10.10.10.0/24 | switches, APs, gateway, Intel AMT/BMC | static/reserved |
| LAB | 20 | 10.10.20.0/24 | cluster nodes, bootstrap node | UniFi DHCP (reserved per MAC) + proxy-DHCP for PXE |
| SERVICES | 30 | 10.10.30.0/24 | k3s LoadBalancer IPs (kube-vip / ServiceLB) | none (static pool) |
| USERS | 40 | existing LAN | laptops, phones of people | UniFi |
| IOT | 50 | 10.10.50.0/24 | Home Assistant devices, Sonos, heat pump, FlockFence base | UniFi |
| GUEST | 60 | 10.10.60.0/24 | visitors, seasonal workers | UniFi, isolated |

Kubernetes internal ranges (k3s defaults): pods 10.42.0.0/16, services 10.43.0.0/16.
Do not reuse these anywhere else.

## Firewall (zone policy)

Default deny between zones; allow only:

| From -> To | Allowed |
|------------|---------|
| USERS -> SERVICES | HTTPS (443) to ingress |
| USERS -> LAB | SSH only from admin devices (or only via Tailscale) |
| LAB -> Internet | yes (package mirrors, GitHub, model downloads); later via egress allowlist for agent namespaces |
| LAB -> IOT | only from the namespace that needs it (e.g. HA if moved), specific ports |
| IOT -> anything | Internet only for devices that need cloud; nothing to LAB |
| GUEST -> anything | Internet only |
| MGMT | reachable only from admin devices / Tailscale |

## DNS and names

- Internal zone: `lab.<domain>` (question D18). Nodes: `<host>.lab.<domain>`; services:
  `<app>.<env>.lab.<domain>`.
- Records from k8s via **external-dns** to a DNS server we control (options: the UniFi
  gateway's local DNS, or a small CoreDNS/Technitium in the cluster with the gateway
  forwarding `lab.<domain>` to it).
- TLS: **cert-manager** with Let's Encrypt **DNS-01** (works for internal-only names, no port
  opened). Needs an API token from the domain's DNS provider - a **(you)** step.

## Remote access

- **Tailscale** on every node and admin device (ADR-0006). Tags per role
  (`tag:lab-node`, `tag:gpu`, `tag:bootstrap`), ACL policy file in git
  (`network/tailscale-acl.hujson` when phase 1 starts).
- Kubernetes API, SSH and Grafana reachable only over the tailnet.
- Break-glass: the gateway's own VPN (WireGuard) with a separate key stored offline.
- No port forwards on the gateway. Public services later only via Cloudflare Tunnel (or
  Tailscale Funnel for small things), after a security review.

## Bandwidth

2.5 GbE ports on the gateway; 1 GbE is fine for the first nodes. Model files are large
(5-70 GB): cache them once in the cluster (shared volume or object storage), never download
per pod.
