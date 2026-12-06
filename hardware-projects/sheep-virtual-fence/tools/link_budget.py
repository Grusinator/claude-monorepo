#!/usr/bin/env python3
"""LoRa link budget, collar -> base station (docs/16 section 6, REQ-RF-01, REQ-RF-02).

    python tools/link_budget.py
    python tools/link_budget.py --base-height 10 --body-loss 15

Plane-earth (two-ray) model beyond the breakpoint, free space before it. Real terrain, trees and
hedges cut the range: confirm with a terrain tool and the sniffer walk (collar_bench.py sniff).
"""
from __future__ import annotations

import argparse
import math

C = 299_792_458.0
# SX1262 datasheet sensitivity at BW 125 kHz (dBm)
SENSITIVITY = {7: -124.0, 8: -127.0, 9: -129.0, 10: -132.0, 11: -134.5, 12: -137.0}
ERP_LIMIT_DBM = 27.0   # 869.40-869.65 MHz, 500 mW ERP (ERC/REC 70-03 band g3 / "h1.6")
DUTY_LIMIT = 0.10


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--freq-mhz", type=float, default=869.525)
    p.add_argument("--tx-dbm", type=float, default=20.0, help="collar LORA_TX_DBM")
    p.add_argument("--tx-ant-dbi", type=float, default=-1.0, help="FPC antenna inside the pod")
    p.add_argument("--body-loss", type=float, default=10.0, help="sheep body and wool, dB")
    p.add_argument("--rx-ant-dbi", type=float, default=5.8)
    p.add_argument("--cable-loss", type=float, default=1.5)
    p.add_argument("--sf", type=int, default=9)
    p.add_argument("--margin", type=float, default=15.0, help="fade margin, dB")
    p.add_argument("--collar-height", type=float, default=0.6)
    p.add_argument("--base-height", type=float, default=6.0)
    p.add_argument("--base-tx-dbm", type=float, default=22.0)
    return p


def max_path_loss(a) -> float:
    return (a.tx_dbm + a.tx_ant_dbi - a.body_loss + a.rx_ant_dbi - a.cable_loss
            - SENSITIVITY[a.sf] - a.margin)


def path_loss(d_m: float, a) -> float:
    lam = C / (a.freq_mhz * 1e6)
    fspl = 20 * math.log10(4 * math.pi * d_m / lam)
    breakpoint = 4 * math.pi * a.collar_height * a.base_height / lam
    if d_m <= breakpoint:
        return fspl
    return 40 * math.log10(d_m) - 20 * math.log10(a.collar_height * a.base_height)


def range_m(a) -> float:
    """Largest distance where the path loss stays within the budget (bisection)."""
    budget = max_path_loss(a)
    lo, hi = 1.0, 100_000.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if path_loss(mid, a) <= budget:
            lo = mid
        else:
            hi = mid
    return lo


def erp_dbm(tx_dbm: float, ant_dbi: float, cable_db: float) -> float:
    return tx_dbm + ant_dbi - cable_db - 2.15  # ERP is relative to a dipole


def main() -> None:
    a = build_parser().parse_args()
    print(f"Max path loss with {a.margin} dB margin: {max_path_loss(a):.1f} dB")
    print(f"Range on flat open land: {range_m(a) / 1000:.2f} km "
          f"(collar {a.collar_height} m, base antenna {a.base_height} m)")
    e = erp_dbm(a.base_tx_dbm, a.rx_ant_dbi, a.cable_loss)
    print(f"Base station ERP: {e:.1f} dBm (limit {ERP_LIMIT_DBM} dBm) "
          f"{'OK' if e <= ERP_LIMIT_DBM else 'TOO HIGH'}")


if __name__ == "__main__":
    main()
