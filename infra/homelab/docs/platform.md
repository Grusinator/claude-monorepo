# Platform: Kubernetes, GitOps, storage, data

## Kubernetes: k3s

**k3s** (ADR-0003): single binary, ~0.5-1 GB RAM for the server, runs well on laptops and
Pis, CNCF-conformant, built-in Traefik ingress, ServiceLB and local-path storage.

- Start: 1 server (SQLite datastore) + agents. Phase 9: 3 servers with embedded etcd, and
  **kube-vip** for a floating API/LoadBalancer IP.
- Installed and upgraded by Ansible (pinned version); later system-upgrade-controller.
- Node labels/taints from inventory roles (`node-role/gpu`, `homelab/always-on=true`).
- Kubeconfig only via Tailscale; per-person OIDC (e.g. via GitHub/Tailscale identity) later.

## GitOps: Argo CD

**Argo CD** (ADR-0004) watches `infra/homelab/kubernetes/` on `main`.

```
kubernetes/
  bootstrap/            # installs Argo CD + the root "app of apps" (applied once by Ansible)
  platform/             # one folder per platform component (Helm chart + values)
    cert-manager/ traefik/ external-dns/ kyverno/ monitoring/ loki/ ksops/
  apps/
    <app>/base/         # Kustomize base
    <app>/overlays/{dev,staging,prod}/
  clusters/homelab/     # ApplicationSets that tie it together
```

- Helm charts pinned by version; images pinned by digest for platform components.
- Sync waves order CRDs -> operators -> workloads.
- Auto-sync with self-heal for dev/staging; prod syncs automatically too, but a change only
  reaches prod through a PR that bumps the prod overlay.
- Drift = alert. Manual `kubectl` edits are reverted by Argo CD.

## Secrets: SOPS + age

ADR-0005. One age key for the cluster (stored only on the bootstrap node and offline backup),
one per admin. `.sops.yaml` rules encrypt `*.sops.yaml` files. Argo CD decrypts with KSOPS.
Ansible reads the same files via the `community.sops` collection. Later option: OpenBao
(open-source Vault fork) + External Secrets Operator when there are many secrets/rotations.

## Ingress and certificates

Traefik (k3s default) -> `*.lab.<domain>` with cert-manager (Let's Encrypt DNS-01).
Internal-only by default. Authentication for internal UIs: an SSO proxy (oauth2-proxy or
Authelia/Pocket ID) in front of tools without their own login.

## Storage

| Stage | Choice | Note |
|-------|--------|------|
| now | **local-path** (k3s default) | data lives on one node; fine for dev/staging |
| phase 9 | **Longhorn** | replicated block storage across 3+ nodes; snapshots + backup to S3 |
| phase 8 | **Garage** or **SeaweedFS** (S3-compatible) | object storage for backups, models, data lake. (MinIO's community edition is no longer a good default.) |
| models | a shared read-mostly volume or object storage bucket | models downloaded once, in a cheap-power window |

Backups (3-2-1): Velero (+ Kopia/restic) for k8s resources and volumes -> object storage
in the cluster -> replicated off-site (e.g. Hetzner Storage Box or Backblaze B2, encrypted
client-side). Database backups via the database operator. **A backup is only real after a
restore test.**

## Databases

**CloudNativePG** for PostgreSQL (with PostGIS for farm/field geometry, pgvector for RAG):
one cluster per app or a shared one with separate databases; WAL + base backups to object
storage; point-in-time restore.

## Data platform and Spark (phase 8)

- **Spark Operator** (Kubeflow) runs `SparkApplication`s as pods; executors land on
  `batch` nodes in cheap windows.
- Storage: Parquet / Delta or Iceberg tables in object storage.
- Orchestration: Dagster (Python-native, good for a small team) or Airflow.
- Notebooks: JupyterHub for exploration, with GPU profiles.
- Be honest about scale: farm and sensor data will fit in PostgreSQL/DuckDB for a long time.
  Spark is for learning and for genuinely large jobs (imagery, lidar, long sensor history);
  the default for analysis is DuckDB/Polars.

## Policy and multi-tenancy

- Pod Security Standards: `restricted` for apps, `baseline` only where needed (with reason).
- Kyverno policies: no `latest` tags, resource requests required, required labels
  (`app`, `homelab/class`, `owner`), images only from allowed registries, no privileged pods
  outside platform namespaces.
- Default-deny NetworkPolicies per namespace; explicit allows.
- ResourceQuotas per environment and per agent namespace.

## Internal services (run on the platform)

| Service | Choice | ADR | Note |
|---------|--------|-----|------|
| Git forge, CI, registry | Forgejo + Forgejo runners | 0010 | all repos move here; mirrored to GitHub |
| Chat | Matrix (Continuwuity) + Element apps | 0012 | rooms for people, agents and alerts |
| Phone push | ntfy | - | alerts |
| AI chat UI | Open WebUI | 0007 | via LiteLLM |
| SSO | Pocket ID or Authelia (decide in phase 3 brief) | - | one login for internal UIs |

## Container registry

Start with **GHCR** (GitHub Container Registry), then Forgejo's built-in registry. Add a local pull-through cache
(Harbor or Zot) when bandwidth or rate limits matter; Harbor also scans images.
