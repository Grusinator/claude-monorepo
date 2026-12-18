# Network

## Internet uplink (today)

There is no wired internet at the moment: everything runs on a **mobile (4G/5G) Wi-Fi router**,
whose network is 192.168.32.0/24 (Home Assistant, Sonos and the desktop are on it). The
UCG-Max is not set up yet. Plan:

```
mobile router (192.168.32.0/24, Wi-Fi for phones, Sonos, HA, desktop)
   | Ethernet
UCG-Max WAN port  ->  LAN ports: USERS (port 1), LAB (port 2 -> plain switch -> Pi + laptops)
```

- **Double NAT** (mobile router + UCG, and usually carrier-grade NAT at the operator too) is fine:
  we open no ports, and Tailscale works through NAT. If the mobile router has a bridge /
  IP-passthrough mode, use it - simpler, one NAT less.
- **The UCG-Max has no Wi-Fi.** Wireless devices stay on the mobile router's Wi-Fi until a UniFi
  access point is added. Devices behind the UCG can reach them (outbound), but not the other
  way round; so **Home Assistant stays on the mobile router's network** for now (Sonos sends
  events back to HA, which would break behind the UCG's NAT).
- **Data volume** matters on mobile: model files are 2-70 GB and OS installs ~3 GB per node.
  Cache everything once inside (an apt cache and the model cache on the Pi/cluster), and do
  big downloads in cheap/quiet hours. Unlimited data is strongly preferred (phase 1 question).
- **Fibre** exists on the property and will be brought back up later. Then the fibre box goes
  into the UCG's WAN port as the primary line, and the mobile router moves to UCG port 4,
  configured as a second WAN for **failover** (the UCG-Max supports this). The LAB/USERS setup
  does not change. Until then the mobile router alone is the uplink.

## VLANs and subnets (proposed)

| VLAN | ID | Subnet | Who | DHCP |
|------|----|--------|-----|------|
| MGMT | 10 | 10.10.10.0/24 | switches, APs, gateway, Intel AMT/BMC | static/reserved |
| LAB | 20 | 10.10.20.0/24 | cluster nodes, bootstrap node (Pi) | UniFi DHCP (reserved per MAC) + proxy-DHCP for PXE |
| SERVICES | 30 | 10.10.30.0/24 | k3s LoadBalancer IPs (kube-vip / ServiceLB) | none (static pool) |
| USERS | 40 | 10.10.40.0/24 | wired admin PC behind the UCG (wireless stays on the mobile router for now) | UniFi |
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

Without a managed switch: assign the LAB VLAN as the native VLAN of one UCG-Max LAN port and
connect the nodes through a plain switch on that port. Everything else stays on the existing
LAN for now. Moving IoT devices to their own VLAN is optional and later: Sonos, Home Assistant
discovery and similar rely on multicast (mDNS/SSDP), which needs the gateway's mDNS reflector
across VLANs.

## DNS and names (ADR-0011)

Yes, we want internal names: typing IPs does not scale, and TLS certificates need names.
We use the existing domain **wsh-it.dk**:

| Name | Points to | Visible |
|------|-----------|---------|
| `<host>.lab.wsh-it.dk` | node IPs in LAB | internal only |
| `*.lab.wsh-it.dk` | the cluster's ingress IP (SERVICES) | internal only |
| `<app>.wsh-it.dk` | a public entry (tunnel), only when something goes public | public |

- **Start (no extra servers)**: put the `*.lab.wsh-it.dk` wildcard and the host records in
  the domain's public DNS, pointing at private 10.10.x.x addresses. They only work from inside
  the LAN or the tailnet, and reveal little. external-dns keeps them updated from Kubernetes.
- **Later, if needed**: an internal resolver (dnsmasq on the Pi, or in the cluster) for
  split-horizon DNS, with Tailscale split DNS sending `lab.wsh-it.dk` to it. Only if we
  want internal names hidden from public DNS or need to work during an internet outage.
- **TLS**: cert-manager with Let's Encrypt **DNS-01** - real certificates for internal-only
  names, no ports opened. This needs an **API** at the DNS provider for wsh-it.dk DanDomain, where wsh-it.dk is today, does not offer one as far as we know, and nothing runs on
  the domain yet, so we move the **DNS hosting** (not the domain registration) to **deSEC**
  (free, open-source, non-profit, Berlin; supports DNSSEC and has an API). It works with
  cert-manager and external-dns through their webhook plugins.
- Some DNS resolvers block answers with private IPs (rebind protection). If a client cannot
  resolve `*.lab.wsh-it.dk`, that is the cause; whitelist the domain there.

## Remote access

- **Tailscale** on every node and admin device (ADR-0006). Tags per role
  (`tag:lab-node`, `tag:gpu`, `tag:bootstrap`), ACL policy file in git
  (`network/tailscale-acl.hujson` when phase 1 starts).
- Kubernetes API, SSH and Grafana reachable only over the tailnet.
- Break-glass: the gateway's own VPN (WireGuard) with a separate key stored offline.
- No port forwards on the gateway. Public services later (`<app>.wsh-it.dk`) only via a
  tunnel: preferred is a small EU VPS (e.g. Hetzner) running an open-source tunnel (Pangolin or
  plain WireGuard + reverse proxy); Cloudflare Tunnel only as fallback. After a security review.

## Bandwidth

2.5 GbE ports on the gateway; 1 GbE is fine for the first nodes. Model files are large
(5-70 GB): cache them once in the cluster (shared volume or object storage), never download
per pod.
