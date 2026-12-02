"""System-level requirements checked by calculation: power, radio, cost, alerts, traceability."""
import csv
import re
import subprocess
import sys
import time
from pathlib import Path

from flockfence import protocol as P

from .conftest import MASTER

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import link_budget as lb  # noqa: E402
import power_budget as pb  # noqa: E402


def budget(*args):
    return pb.year_balance(pb.build_parser().parse_args(list(args)))


# verifies: REQ-PWR-01
def test_average_current_default_settings_within_5_ma():
    assert budget()["avg_ma"] <= 5.0


# verifies: REQ-PWR-02
def test_runs_all_year_in_denmark_typical_weather():
    r = budget()
    assert not r["flat"] and r["min_soc_mah"] > 0.25 * 7000 * 0.8  # keeps a quarter in reserve


# verifies: REQ-PWR-03
def test_pessimistic_winter_needs_and_is_solved_by_the_winter_preset():
    assert budget(*pb.PESSIMISTIC)["flat"]  # documents why the winter preset exists
    r = budget(*pb.PESSIMISTIC, *pb.WINTER)
    assert not r["flat"] and r["autonomy_days"] >= 60


# verifies: REQ-RF-01
def test_link_budget_range_open_land():
    a = lb.build_parser().parse_args([])
    assert lb.range_m(a) >= 1500
    low = lb.build_parser().parse_args(["--base-height", "3"])
    assert lb.range_m(low) >= 1500  # still OK with a low base antenna


# verifies: REQ-RF-02
def test_erp_and_duty_cycle_within_g3_limits():
    a = lb.build_parser().parse_args([])
    assert lb.erp_dbm(a.base_tx_dbm, a.rx_ant_dbi, a.cable_loss) <= lb.ERP_LIMIT_DBM
    assert lb.erp_dbm(a.tx_dbm, 2.0, 0) <= lb.ERP_LIMIT_DBM  # collar even with a 2 dBi antenna
    frame = 8 + 30 + 16
    # collar worst case: training preset (report every 300 s) + an event storm of 60 events/h,
    # each with a retry
    collar_s = (3600 / 300 + 60 * 2) * P.lora_airtime_ms(frame) / 1000
    assert collar_s / 3600 <= lb.DUTY_LIMIT / 5  # at most a fifth of the limit
    # base station: the firmware enforces the limit itself (it refuses to transmit past it)
    src = (ROOT / "firmware/base-station/base-station.ino").read_text(encoding="utf-8")
    m = re.search(r"#define DUTY_CYCLE_MAX_MS_PER_HOUR (\d+)UL", src)
    assert m and int(m.group(1)) <= 360_000
    assert "airtimeThisHour() + radio.airtimeMs(n) > DUTY_CYCLE_MAX_MS_PER_HOUR" in src


def base_hour_s(collars, fence_vertices, acks_per_collar=6):
    chunks = -(-fence_vertices // 12)
    per = (chunks * P.lora_airtime_ms(8 + 4 + 12 * 8 + 16) + P.lora_airtime_ms(8 + 21 + 16)
           + acks_per_collar * P.lora_airtime_ms(8 + 4 + 16))
    return collars * per / 1000


# verifies: REQ-FUN-05 REQ-RF-02
def test_fence_change_reaches_100_collars_within_an_hour():
    """A fence change for 100 collars (fence <= 24 vertices) fits in one hour of 10 % duty.
    A 64-vertex fence for 100 collars does not: it takes about 2 hours (documented in docs/09)."""
    assert base_hour_s(100, 24) / 3600 <= lb.DUTY_LIMIT
    assert base_hour_s(100, 64) / 3600 > lb.DUTY_LIMIT


# verifies: REQ-CST-01
def test_collar_bom_cost():
    rows = [r for r in csv.DictReader(open(ROOT / "hardware/bom.csv", encoding="utf-8"))
            if r["assembly"] == "collar"]
    total = sum(float(r["qty"]) * float(r["approx_eur_each"] or 0) for r in rows)
    stim_only = sum(float(r["qty"]) * float(r["approx_eur_each"] or 0) for r in rows
                    if r["notes"].startswith("[stim]"))
    assert stim_only > 0, "pulse-path parts must be marked [stim] in bom.csv"
    assert total <= 140, total
    assert total - stim_only <= 125, total - stim_only


# verifies: REQ-FUN-08
def test_real_collar_alert_is_pushed_to_phone(service, db):
    sent = []
    service.alerts.ntfy_url = "https://ntfy.invalid/x"
    service.alerts._deliver = lambda *a: sent.append(a)
    db.add_device(101, "Dolly")
    key = P.derive_device_key(MASTER, 101)
    ev = P.EventMsg(P.Event.ESCAPED, 0, 55.6195, 11.8516, -12.0, 3900)
    service.handle_uplink(P.seal(key, P.MsgType.UP_EVENT, 101, 1, P.DIR_UP, ev.encode()))
    time.sleep(0.1)
    assert sent and "Escaped" in sent[0][0]


# verifies: REQ-FUN-10
def test_low_battery_alert(service, db):
    db.add_device(101, "Dolly")
    key = P.derive_device_key(MASTER, 101)
    st = P.Status(55.6209, 11.8516, 1.5, 50.0, service.low_batt_mv - 100, 8, 12, P.State.SAFE,
                  0x81, 0, 1, 0, 0, 50, 3)
    service.handle_uplink(P.seal(key, P.MsgType.UP_STATUS, 101, 1, P.DIR_UP, st.encode()))
    assert any("battery" in a["title"].lower() for a in service.alerts.history)


def test_every_requirement_is_verified_and_every_tag_is_known():
    r = subprocess.run([sys.executable, str(ROOT / "tools/trace.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


# verifies: REQ-SAF-06 REQ-SAF-07 REQ-SAF-09 REQ-SAF-10 REQ-FUN-16
def test_pulse_gate_rev3_cosimulation():
    """Runs the ngspice co-simulation of PB2 rev3 (all scenarios x corners). Skipped if ngspice
    is not installed (hardware/sim/README.md)."""
    import pytest
    sim = ROOT / "hardware/sim/run.py"
    ng = ROOT / "hardware/sim/.ngspice/Spice64/bin/ngspice_con.exe"
    import shutil
    if not ng.exists() and not shutil.which("ngspice"):
        pytest.skip("ngspice not installed")
    r = subprocess.run([sys.executable, str(sim), "rev3"], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0 and "ALL PASS" in r.stdout, r.stdout[-3000:]
