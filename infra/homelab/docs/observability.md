# Observability

## Stack

| Signal | Tool | Retention (start) |
|--------|------|-------------------|
| Metrics | **kube-prometheus-stack** (Prometheus, Alertmanager, Grafana, node-exporter, kube-state-metrics) | 15 days local; downsampled long-term later (VictoriaMetrics or Thanos if needed) |
| Logs | **Loki** + **Grafana Alloy** (collector) | 14 days |
| Traces | Tempo + OpenTelemetry (later, when apps are instrumented) | 7 days |
| GPU | NVIDIA **DCGM exporter** (AMD: device-metrics-exporter) | with metrics |
| Power | smart plugs (Shelly) per node -> Prometheus; **Kepler** for per-pod estimates | 1 year (small) |
| Electricity price | price fetcher exporter (see [energy.md](energy.md)) | 1 year |
| Uptime from outside | **Gatus** or Uptime Kuma on the bootstrap node + external dead-man's switch (healthchecks.io) | - |
| CI and quality | GitHub Actions exporter, Sonar metrics | 1 year |
| AI usage | LiteLLM metrics (tokens, latency, spend per key) | 1 year |

Everything is deployed by Argo CD; dashboards and alert rules are **code** in
`kubernetes/platform/monitoring/` (Grafana dashboards as JSON/ConfigMaps, PrometheusRules).

## Dashboards (first set)

1. **Overview**: nodes up/asleep, cluster CPU/RAM, failing pods, Argo CD sync status, alerts.
2. **Energy & cost**: watts per node, kWh today/month, current price and cheap windows,
   kr per day, kr per workload class.
3. **GPU**: utilisation, VRAM, temperature, power, loaded models, tokens/s.
4. **AI gateway**: requests, latency, errors, spend per key, fallback to Claude rate.
5. **Delivery**: CI duration and failures, deploy frequency, quality scores per app.
6. **Security**: Trivy/Kyverno findings, failed SSH/login attempts, gateway IDS events.

## Alerting

- Alertmanager routes: **critical** -> phone push (ntfy, self-hosted or ntfy.sh) at any time;
  **warning** -> push during daytime + daily digest; **info** -> dashboard only.
- Every alert has a runbook link (`docs/runbooks/<alert>.md`) saying what to check and do.
- First alerts: node down (unexpected - not asleep by plan), disk > 85 %, certificate expiry
  < 14 d, backup older than 26 h, Argo CD out of sync > 30 min, pod crash-looping, GPU
  temperature high, UPS on battery, electricity spend above daily budget, agent budget 80 %.
- **Dead-man's switch**: Prometheus sends a heartbeat to an external service; if it stops,
  you get a mail/push. Monitors the monitor.
- Planned sleep is not an outage: the power manager marks nodes `homelab/asleep=true` and
  alerts ignore them.

## Logs and privacy

Logs may contain personal data (farm customers, employees). Keep retention short, do not log
secrets or tokens (lint rules + Loki redaction where possible), and restrict Grafana log
access to admins.
