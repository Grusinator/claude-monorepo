# 0011. Names under wsh-it.dk, internal zone lab.wsh-it.dk

Status: Proposed
Date: 2026-12-18

## Context
Services need stable names and real TLS certificates, both internally and, maybe later,
publicly. The owner has the domain wsh-it.dk.

## Decision
- Internal names under `lab.wsh-it.dk` (`<host>.lab.wsh-it.dk`, `*.lab.wsh-it.dk` -> ingress).
  Start by publishing them in the domain's public DNS with private IPs (no internal DNS server
  to run); external-dns manages the records.
- Public services, if ever, as `<app>.wsh-it.dk` through a tunnel (separate ADR then).
- DNS hosting moves from DanDomain (no API that we know of) to **deSEC** (open-source,
  non-profit, EU, free, DNSSEC, API). The domain stays registered at DanDomain; only the
  nameservers change. Nothing runs on the domain, so the switch is risk-free.
- Certificates from Let's Encrypt via cert-manager DNS-01 against deSEC.

## Alternatives considered
- Cloudflare DNS - free and polished, but a US provider; our principle prefers open source/EU.
- Split-horizon DNS on our own resolver from day one - hides internal names, works offline,
  but is one more always-on critical service. Kept as the later step.
- `.home.arpa` / `.internal` names - free, but no public certificates; every device would need
  our own CA.

## Consequences
Internal hostnames are visible in public DNS (only private IPs). Internal names fail during an
internet outage unless we add the resolver later.
