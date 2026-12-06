#!/usr/bin/env python3
"""FlockFence collar power budget.

Estimates daily consumption from a duty-cycle model and compares it with solar harvest
month by month for a given latitude (irradiation table for Denmark, ~56 N, by default).

Usage:
    python tools/power_budget.py                      # defaults
    python tools/power_budget.py --panel-w 2.0 --near-hours 1
    python tools/power_budget.py --help

All currents are battery-side at ~3.7 V. Numbers come from datasheets plus margin;
measure your own collar with a USB power meter / uCurrent and adjust.
"""
from __future__ import annotations

import argparse
import math

# Mean daily global horizontal irradiation, kWh/m^2/day ( = "peak sun hours"), Denmark.
# Rounded from PVGIS / DMI climate normals.
GHI_DK = {
    "Jan": 0.55, "Feb": 1.20, "Mar": 2.30, "Apr": 3.80, "May": 5.00, "Jun": 5.50,
    "Jul": 5.20, "Aug": 4.30, "Sep": 2.80, "Oct": 1.50, "Nov": 0.65, "Dec": 0.35,
}


def lora_airtime_ms(payload_len: int, sf: int = 9, bw_hz: int = 125_000, cr: int = 1,
                    preamble: int = 8, explicit_header: bool = True, crc: bool = True) -> float:
    """Semtech SX126x time-on-air formula. cr: 1 => 4/5 ... 4 => 4/8."""
    t_sym = (2 ** sf) / bw_hz * 1000.0
    de = 1 if (sf >= 11 and bw_hz == 125_000) else 0
    ih = 0 if explicit_header else 1
    num = 8 * payload_len - 4 * sf + 28 + (16 if crc else 0) - 20 * ih
    n_payload = 8 + max(math.ceil(num / (4 * (sf - 2 * de))) * (cr + 4), 0)
    return (preamble + 4.25) * t_sym + n_payload * t_sym


def daily_consumption_mah(a: argparse.Namespace) -> dict[str, float]:
    gnss_ma = a.gnss_ma
    out: dict[str, float] = {}

    # Sleep floor: nRF52840 System ON idle + RAK19007 regulator + LIS3DH 10 Hz LP + bq24074 leakage
    out["sleep floor"] = a.sleep_ma * 24

    # GNSS
    rest_fixes = a.rest_hours * 3600 / a.rest_interval_s
    out["GNSS resting"] = rest_fixes * a.fix_s * gnss_ma / 3600 + a.rest_hours * a.gnss_backup_ma
    far_fixes = a.far_hours * 3600 / a.far_interval_s
    out["GNSS grazing (far)"] = far_fixes * a.fix_s * gnss_ma / 3600 + a.far_hours * a.gnss_backup_ma
    out["GNSS near fence (1 Hz)"] = a.near_hours * gnss_ma

    # MCU awake while polling GNSS (I2C), roughly proportional to GNSS on-time
    gnss_on_h = (rest_fixes + far_fixes) * a.fix_s / 3600 + a.near_hours
    out["MCU active"] = gnss_on_h * a.mcu_active_ma

    # LoRa
    msgs = 24 * 3600 / a.report_s + a.events_per_day
    toa_s = lora_airtime_ms(a.frame_bytes) / 1000
    out["LoRa TX"] = msgs * toa_s * a.tx_ma / 3600
    out["LoRa RX windows"] = msgs * a.rx_window_s * a.rx_ma / 3600

    # Actuators
    out["Buzzer"] = a.audio_s_per_day * a.buzzer_ma / 3600
    out["Pulse module"] = a.pulses_per_day * a.pulse_s * a.pulse_ma / 3600
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--panel-w", type=float, default=1.5, help="panel STC rating, W")
    p.add_argument("--derate", type=float, default=0.40,
                   help="system derate: tilt/orientation on a moving animal, wool shading, dirt, "
                        "low-light efficiency, charger efficiency (0.35-0.5 realistic)")
    p.add_argument("--battery-mah", type=float, default=7000)
    p.add_argument("--usable", type=float, default=0.80, help="usable fraction (cold, ageing, cut-off)")
    p.add_argument("--sleep-ma", type=float, default=0.06)
    p.add_argument("--gnss-ma", type=float, default=27.0, help="ZOE-M8Q acquisition/tracking")
    p.add_argument("--gnss-backup-ma", type=float, default=0.03)
    p.add_argument("--fix-s", type=float, default=3.0, help="avg on-time per periodic hot-start fix")
    p.add_argument("--mcu-active-ma", type=float, default=2.5)
    p.add_argument("--rest-hours", type=float, default=10)
    p.add_argument("--rest-interval-s", type=float, default=900)
    p.add_argument("--far-hours", type=float, default=12)
    p.add_argument("--far-interval-s", type=float, default=30)
    p.add_argument("--near-hours", type=float, default=2)
    p.add_argument("--report-s", type=float, default=600)
    p.add_argument("--events-per-day", type=float, default=10)
    p.add_argument("--frame-bytes", type=int, default=8 + 30 + 16, help="header + STATUS + tag")
    p.add_argument("--tx-ma", type=float, default=95, help="SX1262 @ +20 dBm")
    p.add_argument("--rx-ma", type=float, default=6)
    p.add_argument("--rx-window-s", type=float, default=2.0)
    p.add_argument("--audio-s-per-day", type=float, default=60)
    p.add_argument("--buzzer-ma", type=float, default=35)
    p.add_argument("--pulses-per-day", type=float, default=2)
    p.add_argument("--pulse-s", type=float, default=0.5)
    p.add_argument("--pulse-ma", type=float, default=1500)
    return p


# Winter preset (docs/00, "conservation"-like intervals, fewer hours near the line)
WINTER = ["--report-s", "900", "--far-interval-s", "60", "--rest-interval-s", "1800",
          "--near-hours", "0.5", "--events-per-day", "4", "--audio-s-per-day", "20"]
PESSIMISTIC = ["--derate", "0.2", "--usable", "0.6"]


def year_balance(a: argparse.Namespace) -> dict:
    """Day-by-day state of charge over a year starting full on 1 Oct. Returns the lowest SoC (mAh),
    the month it happens and the zero-sun autonomy in days."""
    total = sum(daily_consumption_mah(a).values())
    usable = a.battery_mah * a.usable
    days = {"Jan": 31, "Feb": 28, "Mar": 31, "Apr": 30, "May": 31, "Jun": 30, "Jul": 31, "Aug": 31,
            "Sep": 30, "Oct": 31, "Nov": 30, "Dec": 31}
    order = ["Oct", "Nov", "Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep"]
    soc, low, low_m = usable, usable, "Oct"
    for m in order:
        harvest = a.panel_w * GHI_DK[m] * a.derate / 3.7 * 1000
        for _ in range(days[m]):
            soc = min(usable, soc + harvest - total)
            if soc < low:
                low, low_m = soc, m
    return {"daily_mah": total, "avg_ma": total / 24, "min_soc_mah": low, "min_month": low_m,
            "autonomy_days": usable / total, "flat": low <= 0}


def main() -> None:
    a = build_parser().parse_args()

    use = daily_consumption_mah(a)
    total = sum(use.values())
    print(f"LoRa airtime for a {a.frame_bytes}-byte frame at SF9/125k: "
          f"{lora_airtime_ms(a.frame_bytes):.0f} ms")
    print("\nDaily consumption (mAh at ~3.7 V)")
    for k, v in sorted(use.items(), key=lambda kv: -kv[1]):
        print(f"  {k:<26}{v:7.1f}  ({100 * v / total:4.1f} %)")
    print(f"  {'TOTAL':<26}{total:7.1f}  = {total * 3.7 / 1000:.2f} Wh/day, avg {total / 24:.2f} mA")

    usable = a.battery_mah * a.usable
    print(f"\nBattery: {a.battery_mah:.0f} mAh, usable ~{usable:.0f} mAh "
          f"=> {usable / total:.0f} days with zero sun")

    print(f"\nSolar harvest, {a.panel_w} W panel, derate {a.derate}")
    print("  Month  harvest mAh/day  balance mAh/day")
    worst = 1e9
    for m, ghi in GHI_DK.items():
        harvest = a.panel_w * ghi * a.derate / 3.7 * 1000
        bal = harvest - total
        worst = min(worst, bal)
        flag = "" if bal >= 0 else f"  (battery lasts {usable / -bal:.0f} days from full)"
        print(f"  {m:<5}  {harvest:15.0f}  {bal:+15.0f}{flag}")
    if worst >= 0:
        print("\nEnergy-positive all year.")


if __name__ == "__main__":
    main()
