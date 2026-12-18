# Security

## What we protect

Business data (farm, wood production, customers - GDPR), source code and credentials
(GitHub, cloud APIs, Claude), the farm's operational systems (Home Assistant, FlockFence,
heat pump), and the availability of the services the business runs on.

## Threat model (short)

| Threat | Example | Main controls |
|--------|---------|---------------|
| Internet attack on exposed services | scanned port, vulnerable web app | nothing exposed; Tailscale; later Cloudflare Tunnel + WAF; patching |
| Compromised or misled agent | prompt injection in an issue makes an agent exfiltrate secrets or push malware | least privilege, egress allowlist, no prod creds, human merge ([agents.md](agents.md)) |
| Supply chain | malicious package, image, Helm chart, model file, agent skill | pinned versions/digests, Renovate with review, Trivy, SBOM, signatures, allowed registries |
| Lateral movement from IoT | hacked smart device reaches servers | VLAN separation, default-deny firewall |
| Stolen/lost laptop node | data on disk | full-disk encryption (Clevis/Tang or TPM), no long-lived secrets on nodes |
| Ransomware / operator error | encrypted or deleted data | 3-2-1 backups, one copy immutable/off-site, restore tests |
| Credential theft | phished GitHub login, leaked token | MFA everywhere (hardware key for admin), short-lived tokens, gitleaks, secret rotation |
| Physical/environment | power cut, heat, dust, lightning | UPS, surge protection, monitoring, cabinet |

## Controls by layer

**Accounts and identity**
- MFA on GitHub, Tailscale, UniFi, domain registrar, cloud/AI accounts; passkeys/hardware key
  for admin accounts. Recovery codes stored offline.
- Separate bot identities: GitHub App for agents, separate accounts for OpenClaw.
- SSO for internal UIs (one identity provider, later), no shared passwords.

**Network** - see [network.md](network.md): VLANs, zone firewall default deny, no port
forwards, IDS/IPS on the gateway, DNS filtering, Tailscale ACLs by tag.

**Hosts**
- Ubuntu LTS, unattended security upgrades, rolling reboots.
- SSH: keys only, no root login, admin access via Tailscale SSH or bastion; `devsec.hardening`
  baseline (CIS-inspired), nftables host firewall, auditd.
- Disk encryption on laptops (decision in phase 2).

**Kubernetes**
- Pod Security `restricted` by default, Kyverno policies, default-deny NetworkPolicies.
- RBAC: humans via groups; no cluster-admin for apps or agents; Argo CD projects limit
  which namespaces each app may touch.
- Secrets: SOPS in git, encryption at rest for k8s secrets (k3s `--secrets-encryption`).
- Image policy: only GHCR (our org) and approved upstream registries; signed images for our own.
- Trivy Operator for continuous in-cluster scanning; audit log enabled.

**Software delivery** - see [cicd-quality.md](cicd-quality.md): branch protection,
CODEOWNERS, secret scanning, SAST, dependency review, image scanning, SBOM, signing.

**Data**
- Classify per app: public / internal / personal / confidential. Personal data only where
  needed, with retention defined in the app brief.
- Backups encrypted client-side; off-site copy; quarterly restore test.

## Routines

| When | What |
|------|------|
| Continuous | Renovate PRs, Trivy, unattended-upgrades, IDS alerts |
| Weekly | review security dashboard, merge security updates |
| Monthly | review Tailscale/GitHub access lists, agent permissions and spend |
| Quarterly | restore test, rotate long-lived secrets, review this threat model |
| After incidents | blameless post-mortem with actions ([ways-of-working.md](ways-of-working.md)) |

## Compliance note

The business processes customer/employee data, so GDPR applies (records of processing,
data processing agreements with cloud providers such as Anthropic/GitHub). NIS2 is unlikely
to apply to a small farm business, but check if you supply critical sectors (e.g. food
supply chain) - question for your accountant/advisor.
