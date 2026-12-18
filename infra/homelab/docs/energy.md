# Energy and electricity prices

## Why

Danish electricity prices vary a lot hour to hour (and now per 15 minutes): cheap at night
and on windy/sunny days, expensive in the evening peak (17-21), when grid tariffs are also
highest. A homelab that does heavy work at the right time, and sleeps otherwise, can cut its
bill substantially without being slower for anyone who matters.

## Rule of thumb

`1 W running all year = 8.76 kWh`. At an all-in price of P kr/kWh that is `8.76 x P` kr/year.
Fill in P from your own bill (energy price + grid tariff + taxes + VAT):

| All-in price | 1 W all year | 50 W all year | 300 W all year |
|--------------|--------------|---------------|----------------|
| 1.0 kr/kWh | 9 kr | 440 kr | 2,600 kr |
| 2.0 kr/kWh | 18 kr | 880 kr | 5,300 kr |

## Our contract: Norlys, hourly price, DK1

Norlys charges an **hourly (spot) price**, so both the energy price and the grid tariff vary
over the day, and moving work to cheap windows pays off on both. For reference:

| Part of the price | Varies over the day? |
|-------------------|----------------------|
| Energy, if the contract is an **hourly (spot) price** | yes - often several kr/kWh between night and evening peak |
| Energy, if the contract is a **monthly variable price** | no - same price all month |
| **Grid tariff** (the local grid company, time-of-use) | yes - highest 17-21, lowest at night, for everyone |
| Taxes, Energinet fees | no |

The price fetcher computes: spot price + Norlys' markup per kWh + grid tariff for the hour +
taxes + VAT. Norlys' markup and the grid company's tariff are config values, read from the
bill/contract (a task in phase 7).

## Strategy

1. **Small always-on core.** Only `critical` workloads run 24/7, on the lowest-watt nodes.
   Target always-on budget: **< 40 W** for gateway + switch + control node in stage 2.
2. **Sleep what's idle.** Workers and the GPU node suspend when they have nothing to do and
   wake on demand (Wake-on-LAN).
3. **Shift what's flexible.** `flexible` workloads (see [architecture.md](architecture.md))
   wait for the cheapest window that meets their deadline.
4. **Measure everything.** Watts per node, kWh and kr per day, per workload class.
5. **Use the heat.** In winter a GPU node's heat replaces some heating; schedule big jobs
   where that helps.
6. **Use own production**: no solar yet, but planned. When it comes, surplus counts as price ~0
   and the price fetcher reads production from Home Assistant; the design already allows for it.

## Components (phase 7)

```mermaid
flowchart LR
  eds[Energi Data Service API<br/>day-ahead prices DK1/DK2<br/>+ grid tariffs] --> pf[price fetcher<br/>Prometheus exporter]
  ha[Home Assistant<br/>solar, smart plugs] --> pf
  pf --> sig[price signal:<br/>cheap / normal / expensive<br/>+ next cheap window]
  sig --> sched[batch release<br/>Kueue / KEDA / CronJob gates]
  sig --> pm[node power manager]
  pending[pending pods needing a node] --> pm
  pm -->|drain + suspend| nodes[workers / GPU node]
  pm -->|Wake-on-LAN| nodes
```

- **Price fetcher** (small Python tool in `tools/`, with tests): pulls day-ahead prices from
  Energi Data Service (`api.energidataservice.dk`, dataset `DayAheadPrices`, 15-minute
  resolution) for our price area **DK1** (West Denmark), adds the grid company's tariffs (`DatahubPricelist`) and
  taxes, and exports `homelab_electricity_price_kr_per_kwh` plus a forecast for the next 24-36 h.
  No API key needed. Home Assistant may already have this data (Energi Data Service
  integration) - reuse it if so.
- **Batch release**: flexible jobs are created *suspended* with a deadline annotation; a
  controller un-suspends them in the cheapest window that still meets the deadline. Kueue
  (job queueing) or a small custom controller - decided in the phase 7 brief.
- **Node power manager**: like a cluster autoscaler for bare metal. Drains and suspends a
  node after N minutes with no non-DaemonSet pods; wakes it (WoL from the bootstrap node)
  when a pending pod needs its label (e.g. GPU) or when a cheap window opens with queued
  work. Never touches `always-on` nodes. Marks nodes `homelab/asleep` so alerts ignore them.
- **Kepler** estimates power per pod, so we can see kr per workload.

## Policies (proposed defaults)

| Class | Rule |
|-------|------|
| `critical` | always runs; counts against the always-on budget |
| `interactive` | wakes nodes on request; GPU node goes back to sleep after 15 min idle |
| `flexible` | runs in the cheapest windows before its deadline (default deadline: 24 h); never in the top 20 % most expensive hours unless the deadline forces it |

The thresholds live in config (git) and are tuned with real numbers after a month of metering.
