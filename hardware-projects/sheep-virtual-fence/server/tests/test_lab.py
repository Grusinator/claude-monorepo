"""Mock lab: scenarios and fault injection drive the real service; the API exposes them."""
import time

from fastapi.testclient import TestClient

from flockfence import protocol as P
from flockfence.app import create_app
from flockfence.presets import PRESETS, apply_preset
from flockfence.simulator import SCENARIOS, Simulator

from .conftest import SQUARE

AUTH = {"Authorization": "Bearer t"}


def make_lab(service, db, n=3):
    fid = db.add_fence("sq", SQUARE)
    for i in range(1, n + 1):
        db.add_device(i, f"s{i}", fid)
    sim = Simulator(service, list(range(1, n + 1)), (55.6209, 11.8516), seed=3, report_interval_s=0)
    for c in sim.collars.values():
        c.uplink(service, P.MsgType.UP_HELLO, P.Hello(0x100, 0, 0, 0).encode())
    return sim


def run(sim, seconds):
    for _ in range(seconds):
        sim.tick()


# verifies: REQ-RF-03
def test_counters_survive_restart(service, db):
    sim = make_lab(service, db, 1)
    run(sim, 3)
    # a "restarted" simulator must not be rejected as replay
    sim2 = Simulator(service, [1], (55.6209, 11.8516), seed=4, report_interval_s=0)
    time.sleep(0.2)
    sim2.collars[1].counter = max(sim2.collars[1].counter, sim.collars[1].counter)
    sim2.tick()
    assert service.stats["replay"] == 0


# verifies: REQ-SAF-15 REQ-FUN-14
def test_cast_sheep_triggers_inactivity_alert(service, db):
    sim = make_lab(service, db, 2)
    sim.run_scenario("cast_sheep")
    run(sim, service.inactivity_reports * 2 + 4)
    assert any("No movement" in a["title"] and "s1" in a["title"] for a in service.alerts.history)


# verifies: REQ-FUN-10 REQ-SAF-11
def test_winter_battery_walks_the_ladder(service, db):
    sim = make_lab(service, db, 1)
    sim.run_scenario("winter_battery")
    sim.speed = 20
    run(sim, 40)
    codes = [(e["code"], e["arg"]) for e in db.events(500)]
    assert (P.Event.LOW_BATTERY, 1) in codes and (P.Event.LOW_BATTERY, 2) in codes
    st = db.device(1)["status"]
    assert "critical" in st["flag_names"] and "armed" not in st["flag_names"]


# verifies: REQ-SAF-03 REQ-FUN-14
def test_bad_gps_suppresses_cues_and_reports_gnss_lost(service, db):
    sim = make_lab(service, db, 2)
    sim.run_scenario("bad_gps")
    run(sim, 40)
    codes = [e["code"] for e in db.events(500)]
    assert P.Event.GNSS_LOST in codes
    assert P.Event.WARNING_START not in codes and P.Event.PULSE not in codes


# verifies: REQ-FUN-09
def test_dead_zone_creates_gaps_and_offline_alert(service, db):
    sim = make_lab(service, db, 2)
    run(sim, 2)
    sim.run_scenario("dead_zone")
    before = db.device(1)["last_seen"]
    run(sim, 10)
    assert db.device(1)["last_seen"] == before  # nothing got through
    assert sim.collars[2].stats["lost"] > 0
    service.clock = lambda: time.time() + 600
    service.check_offline(2)
    assert any("No contact" in a["title"] and "s1" in a["title"] for a in service.alerts.history)


# verifies: REQ-FUN-03 REQ-FUN-14
def test_breakout_escapes_and_alerts(service, db):
    sim = make_lab(service, db, 3)
    sim.run_scenario("breakout")
    run(sim, 200)
    assert any(("Escaped" in a["title"] or "Outside" in a["title"]) for a in service.alerts.history)


# verifies: REQ-SAF-13
def test_virtual_collar_alerts_are_marked_test_and_never_pushed(service, db):
    sent = []
    service.alerts.ntfy_url = "https://ntfy.invalid/x"
    service.alerts._deliver = lambda *a: sent.append(a)
    sim = make_lab(service, db, 2)
    sim.run_scenario("cast_sheep")
    run(sim, service.inactivity_reports * 2 + 4)
    titles = [a["title"] for a in service.alerts.history]
    assert titles and all(t.startswith("🧪 TEST:") for t in titles)
    assert all(a["test"] for a in service.alerts.history)
    time.sleep(0.1)
    assert sent == []  # no phone push for simulated sheep
    assert service.public_device(db.device(1))["virtual"] is True


# verifies: REQ-FUN-14
def test_base_outage_drops_everything_then_recovers(service, db):
    sim = make_lab(service, db, 2)
    sim.run_scenario("base_outage")
    rx0 = service.stats["rx"]
    run(sim, 5)
    assert service.stats["rx"] == rx0
    sim._timers = [(0, sim._timers[0][1])]  # fast-forward the 3-minute timer
    run(sim, 3)
    assert service.stats["rx"] > rx0


# verifies: REQ-SAF-01 REQ-FUN-11
def test_presets_never_enable_stimulus():
    cfg = P.CollarConfig(stim_enabled=True, learning_mode=False)
    for name in PRESETS:
        out = apply_preset(cfg, name)
        assert out.stim_enabled is False
        assert out.learning_mode is True


# verifies: REQ-FUN-14 REQ-FUN-12 REQ-FUN-11
def test_lab_api(service, db):
    sim = make_lab(service, db, 2)
    c = TestClient(create_app(service, "t", None, sim=sim))
    v = c.get("/api/lab").json()
    assert {s["id"] for s in v["scenarios"]} == set(SCENARIOS)
    assert c.post("/api/lab/scenario", json={"id": "breakout"}).status_code == 401
    assert c.post("/api/lab/scenario", json={"id": "breakout"}, headers=AUTH).status_code == 200
    r = c.post("/api/lab/collars/1", json={"gnss": "none", "radio_loss": 0.5, "teleport": [55.62, 11.85]},
               headers=AUTH).json()
    one = next(x for x in r["collars"] if x["id"] == 1)
    assert one["gnss"] == "none" and one["radio_loss"] == 0.5 and abs(one["lat"] - 55.62) < 1e-9
    assert c.post("/api/lab/collars/1", json={"behaviour": "fly"}, headers=AUTH).status_code == 400
    added = c.post("/api/lab/collars", json={"name": "Extra"}, headers=AUTH).json()
    assert len(added["collars"]) == 3 and db.device(101)["name"] == "Extra"
    assert c.post("/api/lab/global", json={"speed": 5, "paused": True}, headers=AUTH).json()["paused"]
    setup = c.get("/api/setup").json()
    assert setup["total"] == 8 and any(s["id"] == "base" and not s["ok"] for s in setup["steps"])
    assert c.post("/api/devices/0/preset", json={"preset": "conservation"}, headers=AUTH).status_code == 200
    assert db.get_config(1).warn_dist_m == 15


# verifies: REQ-FUN-14
def test_lab_absent_without_simulator(service):
    c = TestClient(create_app(service, "t"))
    assert c.get("/api/lab").status_code == 404
