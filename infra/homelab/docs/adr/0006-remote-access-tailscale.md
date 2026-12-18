# 0006. Remote access via Tailscale; nothing exposed directly

Status: Accepted (by the owner, 2026-12-18: Tailscale for now)
Date: 2026-12-18

## Context
The owner and agents need access to SSH, the k8s API, Grafana and internal apps from anywhere.
A farm internet line with open ports is an easy target. Tailscale is already in use
(the main desktop is on a tailnet).

## Decision
All nodes and admin devices join the **tailnet** with role tags and an ACL policy kept in git.
No port forwards on the gateway. The gateway's own WireGuard VPN is break-glass only.
Public services, when needed, go through a tunnel on a small **EU VPS** with open-source
software (Cloudflare Tunnel as fallback) after a security review - new ADR at that time.

## Note on the open-source/EU principle
Tailscale's clients are open source, but its coordination server is a US service (it sees
which devices exist, not the traffic, which is end-to-end WireGuard). We keep it because it is
already in use and needs no open ports. Moving to **Headscale** (open-source coordination
server, on a small EU VPS) is the open-source path and stays possible without changing the
nodes much (round 3, question 3).

## Alternatives considered
- UniFi Teleport/WireGuard only - fine for a person, not for per-service ACLs and machines.
- Headscale (self-hosted control server) - more control, but one more critical thing to run;
  revisit if Tailscale's free plan limits are hit.
- Open ports + reverse proxy - largest attack surface.

## Consequences
Depends on Tailscale's coordination service (existing connections keep working if it is down);
break-glass VPN covers the rest. ACL file must be reviewed like code.
