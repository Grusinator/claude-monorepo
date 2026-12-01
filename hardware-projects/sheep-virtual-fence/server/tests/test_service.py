"""End-to-end over the real protocol: simulated collar <-> service <-> database."""
import random

from flockfence import protocol as P
from flockfence.simulator import SimCollar

from .conftest import MASTER, SQUARE


def make_collar(service, dev_id=101):
    return SimCollar(dev_id, P.derive_device_key(MASTER, dev_id), (55.6209, 11.8516), random.Random(1))


# verifies: REQ-FUN-05
def test_fence_and_config_sync_in_one_session(service, db):
    fid = db.add_fence("sq", SQUARE)
    db.add_device(101, "Dolly", fid)
    cfg = db.get_config(101)
    cfg.warn_dist_m = 12
    db.set_config(101, cfg)
    c = make_collar(service)
    c.uplink(service, P.MsgType.UP_HELLO, P.Hello(0x100, 0, 0, 0).encode())
    dev = db.device(101)
    assert c.fence is not None and c.fence_ver == db.fence(fid)["version"]
    assert c.cfg.warn_dist_m == 12 and c.cfg.cfg_ver == dev["cfg_ver"]
    assert service.pending_summary(dev) == {"commands": 0, "config": False, "fence": False}
    # no resend loop: further uplinks do not re-deliver the same fence/config
    applied = len(c.events)
    c.send_status(service)
    c.uplink(service, P.MsgType.UP_EVENT, P.EventMsg(P.Event.TURNED_BACK, 0, 55.62, 11.85, 5, 3900).encode())
    assert len(c.events) == applied
    assert db.device(101)["reported_fence_ver"] == c.fence_ver


# verifies: REQ-FUN-04 REQ-FUN-05
def test_large_fence_needs_multiple_chunks(service, db):
    import math
    ring = [(55.62 + 0.001 * math.sin(a / 40 * 2 * math.pi), 11.85 + 0.0016 * math.cos(a / 40 * 2 * math.pi))
            for a in range(40)]
    fid = db.add_fence("round", ring)
    db.add_device(102, "Shaun", fid)
    c = make_collar(service, 102)
    c.uplink(service, P.MsgType.UP_HELLO, P.Hello(0x100, 0, 0, 0).encode())
    assert c.fence is not None and len(c.fence.vertices) == 40


# verifies: REQ-RF-03
def test_status_stored_and_replay_rejected(service, db):
    db.add_device(101, "Dolly")
    key = P.derive_device_key(MASTER, 101)
    st = P.Status(55.6209, 11.8516, 1.5, 50.0, 3950, 8, 12, P.State.SAFE, 0x81, 0, 1, 0, 0, 120, 3)
    frame = P.seal(key, P.MsgType.UP_STATUS, 101, 10, P.DIR_UP, st.encode())
    service.handle_uplink(frame, -90, 7)
    dev = db.device(101)
    assert dev["status"]["batt_mv"] == 3950 and dev["last_rssi"] == -90
    assert len(db.track(101, 0)) == 1
    service.handle_uplink(frame)  # same counter again
    assert service.stats["replay"] == 1
    assert len(db.track(101, 0)) == 1


# verifies: REQ-RF-03
def test_unknown_device_and_forged_frame_ignored(service, db):
    db.add_device(101, "Dolly")
    forged = P.seal(bytes(32), P.MsgType.UP_STATUS, 101, 1, P.DIR_UP, bytes(30))
    assert service.handle_uplink(forged) == []
    assert service.stats["rx_bad"] == 1
    stranger = P.seal(bytes(32), P.MsgType.UP_STATUS, 999, 1, P.DIR_UP, bytes(30))
    assert service.handle_uplink(stranger) == []
    assert service.stats["unknown_device"] == 1


# verifies: REQ-SAF-12 REQ-FUN-17
def test_commands_delivered_in_order(service, db):
    db.add_device(101, "Dolly")
    db.queue_command(101, P.Command.DISARM)
    db.queue_command(101, P.Command.LOCATE, 20)
    c = make_collar(service)
    c.send_status(service)
    assert c.stim.disarmed
    assert c.locate_until > 0
    assert db.pending_commands(101) == []


# verifies: REQ-FUN-03 REQ-FUN-08
def test_escape_event_raises_alert(service, db):
    db.add_device(101, "Dolly")
    key = P.derive_device_key(MASTER, 101)
    ev = P.EventMsg(P.Event.ESCAPED, 0, 55.6195, 11.8516, -12.0, 3900)
    service.handle_uplink(P.seal(key, P.MsgType.UP_EVENT, 101, 1, P.DIR_UP, ev.encode()))
    assert any("Escaped" in a["title"] for a in service.alerts.history)
    assert db.events()[0]["code"] == P.Event.ESCAPED


# verifies: REQ-SAF-15
def test_inactivity_alert(service, db):
    db.add_device(101, "Dolly")
    key = P.derive_device_key(MASTER, 101)
    for i in range(service.inactivity_reports):
        st = P.Status(55.6209, 11.8516, 1.5, 50.0, 3950, 8, 12, P.State.SAFE, 0x81, 0, 1, 0, 0, 0, 3)
        service.handle_uplink(P.seal(key, P.MsgType.UP_STATUS, 101, i + 1, P.DIR_UP, st.encode()))
    assert any("No movement" in a["title"] for a in service.alerts.history)


# verifies: REQ-FUN-06
def test_simulated_flock_runs(service, db):
    fid = db.add_fence("sq", SQUARE)
    for i in (1, 2, 3):
        db.add_device(i, f"s{i}", fid)
    collars = [make_collar(service, i) for i in (1, 2, 3)]
    for c in collars:
        c.uplink(service, P.MsgType.UP_HELLO, P.Hello(0x100, 0, 0, 0).encode())
        c.report_interval_s = 0
    for _ in range(60):
        for c in collars:
            c.step(service, 1.0)
    assert all(db.device(i)["status"] for i in (1, 2, 3))
