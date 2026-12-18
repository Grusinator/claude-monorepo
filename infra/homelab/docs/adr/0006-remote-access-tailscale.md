# 0006. Remote access via Tailscale; nothing exposed directly

Status: Proposed
Date: 2026-12-18

## Context
The owner and agents need access to SSH, the k8s API, Grafana and internal apps from anywhere.
A farm internet line with open ports is an easy target. Tailscale is already in use
(the main desktop is on a tailnet).

## Decision
All nodes and admin devices join the **tailnet** with role tags and an ACL policy kept in git.
No port forwards on the gateway. The gateway's own WireGuard VPN is break-glass only.
Public services, when needed, go through **Cloudflare Tunnel** (or Tailscale Funnel for small
things) after a security review - new ADR at that time.

## Alternatives considered
- UniFi Teleport/WireGuard only - fine for a person, not for per-service ACLs and machines.
- Headscale (self-hosted control server) - more control, but one more critical thing to run;
  revisit if Tailscale's free plan limits are hit.
- Open ports + reverse proxy - largest attack surface.

## Consequences
Depends on Tailscale's coordination service (existing connections keep working if it is down);
break-glass VPN covers the rest. ACL file must be reviewed like code.
