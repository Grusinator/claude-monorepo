# Network

## Internet uplink (today)

There is no wired internet at the moment: everything runs on a **mobile 5G router (ZTE MC888 Pro)**,
whose network is 192.168.32.0/24 (Home Assistant, Sonos and the desktop are on it). The
UCG-Max is not set up yet. Plan:

```
ZTE MC888 Pro (5G)  --Ethernet-->  UCG-Max WAN
                                   port 1: USERS  -> switch -> UniFi APs (Wi-Fi), desktop, HA
                                   port 2: LAB    -> switch -> Pi + laptops
                                   port 4: (later) mobile as failover WAN when fibre is back
```

We already have switches, cables and UniFi access points, so **everything moves behind the
UCG**, in two steps:

1. **Router mode (double NAT).** The ZTE stays as it is; the UCG sits behind it. Set up USERS,
   LAB and the UniFi Wi-Fi. Give the UniFi Wi-Fi **the same SSID and password** as the ZTE's
   Wi-Fi, then turn the ZTE's Wi-Fi off: phones, Sonos, the heat pump and Netatmo reconnect to
   the UniFi Wi-Fi by themselves. The desktop with Home Assistant moves to USERS.
2. **Bridge mode.** When everything works behind the UCG, switch the ZTE to bridge mode, so the
   UCG gets the public (usually carrier-NAT) address directly and there is one NAT less. The
   MC888 supports bridge mode; the menu path for the Pro is not confirmed, and some firmware
   versions keep their own Wi-Fi on in bridge mode - turn it off. If bridge mode misbehaves,
   stay in step 1 (it works fine for us: we open no ports).

- **Double NAT** (mobile router + UCG, and usually carrier-grade NAT at the operator too) is fine:
  we open no ports, and Tailscale works through NAT. If the mobile router has a bridge /
  IP-passthrough mode, use it - simpler, one NAT less.
- **Home Assistant must move together with the Sonos.** Sonos sends events back to HA, so they
  must be on the same side of the UCG. When they move, their IPs change: update the Sonos host
  and `advertise_addr` in Home Assistant's `configuration.yaml` (project
  `services/home-assistant`), and reserve fixed IPs for both in the UCG.
- The UniFi APs need **PoE**: a PoE switch port or the PoE injectors that came with them.
- **Data volume** matters on mobile (plan: probably ~200 GB/month; homelab budget 40 GB/month): model files are 2-70 GB and OS installs ~3 GB per node.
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
| USERS | 40 | 10.10.40.0/24 | desktop, HA, phones, Sonos, heat pump, Netatmo (via UniFi Wi-Fi) | UniFi |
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
