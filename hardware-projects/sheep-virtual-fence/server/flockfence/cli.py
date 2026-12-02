"""Command line: python -m flockfence.cli <command>

  init                 create server/.env with fresh random keys + empty database
  init-demo            init + a demo fence + 5 demo collars (ids 101-105) for the simulator
  add-device ID NAME   register a collar (normally done by tools/provision.py)
  run [--simulate] [--port COM7]   start the server (and serial bridge or simulator)
"""
from __future__ import annotations

import argparse
import logging
import sys

from .config import ENV_FILE, Settings, write_new_env

DEMO_FENCE = [  # a ~4 ha demo paddock on an open field on Zealand, Denmark (draw your own in the UI)
    (55.62505, 11.86080), (55.62515, 11.86410), (55.62440, 11.86470),
    (55.62365, 11.86450), (55.62355, 11.86130),
]
DEMO_IDS = [101, 102, 103, 104, 105]
DEMO_NAMES = ["Dolly", "Shaun", "Molly", "Bjørn", "Freja"]


def cmd_init(args) -> None:
    if write_new_env(serial_port=getattr(args, "port", "") or ""):
        print(f"created {ENV_FILE} (contains the master key: keep it secret, back it up)")
    else:
        print(f"{ENV_FILE} already exists, keeping it")
    s = Settings.from_env()
    from .db import DB
    DB(s.db_path)
    print(f"database: {s.db_path}")
    print(f"admin token: {s.admin_token}")


def cmd_init_demo(args) -> None:
    cmd_init(args)
    from .db import DB
    s = Settings.from_env()
    db = DB(s.db_path)
    if not db.fences():
        fid = db.add_fence("Demo paddock", DEMO_FENCE)
    else:
        fid = db.fences()[0]["id"]
    for i, name in zip(DEMO_IDS, DEMO_NAMES):
        if not db.device(i):
            db.add_device(i, name, fid)
    print(f"demo fence #{fid} and collars {DEMO_IDS} ready. Start with:  python -m flockfence.cli run --simulate")


def cmd_add_device(args) -> None:
    from .db import DB
    s = Settings.from_env()
    db = DB(s.db_path)
    db.add_device(args.id, args.name)
    print(f"device {args.id} '{args.name}' added")


def cmd_run(args) -> None:
    import uvicorn

    from .alerts import Alerts
    from .app import create_app
    from .bridge import NullBridge, SerialBridge
    from .db import DB
    from .service import FlockService

    s = Settings.from_env()
    db = DB(s.db_path)
    service = FlockService(db, s.master_key, Alerts(s.ntfy_url, s.webhook_url),
                           low_batt_mv=s.low_batt_mv, inactivity_reports=s.inactivity_reports)
    sim = None
    serial_port = args.port or s.serial_port
    if args.simulate:
        from .geo import Fence
        from .simulator import Simulator

        if args.sim_ids is not None:
            devs = args.sim_ids
        elif serial_port:  # mixed mode: real collars stay real; add virtual ones from the Lab tab
            devs = []
        else:
            devs = [d["id"] for d in db.devices()] or DEMO_IDS
        fences = db.fences()
        start = Fence(fences[0]["vertices"]).centroid() if fences else Fence(DEMO_FENCE).centroid()
        sim = Simulator(service, devs, start, speed=args.speed)
    if serial_port:
        bridge = SerialBridge(serial_port, service)
    elif sim:
        bridge = None
    else:
        logging.warning("no serial port set (FLOCK_SERIAL_PORT / --port) and no --simulate: UI only")
        bridge = NullBridge()

    # lab only: a short offline threshold so 'dead zone' alarms show up within minutes
    offline_min = 2 if sim and not serial_port else s.offline_minutes
    app = create_app(service, s.admin_token, bridge, sim=sim, offline_minutes=offline_min,
                     offline_check_s=30 if sim else 300, alerts_configured=bool(s.ntfy_url or s.webhook_url))
    if bridge:
        bridge.start()
    if sim:
        sim.start()
    port = args.http_port or s.http_port
    print(f"\nFlockFence on http://localhost:{port}  (listening on {args.host or s.http_host})")
    if s.admin_token:
        print(f"Login link (unlocks changes in this browser): http://localhost:{port}/#token={s.admin_token}")
    if sim:
        print("TEST ENVIRONMENT: the Lab simulator is running; virtual collars are marked as virtual/TEST in the UI.")
    print()
    uvicorn.run(app, host=args.host or s.http_host, port=args.http_port or s.http_port, log_level="info")


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles (cp1252) can't print every character
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="flockfence", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("init")
    a.add_argument("--port", default="")
    a.set_defaults(fn=cmd_init)
    a = sub.add_parser("init-demo")
    a.set_defaults(fn=cmd_init_demo)
    a = sub.add_parser("add-device")
    a.add_argument("id", type=int)
    a.add_argument("name")
    a.set_defaults(fn=cmd_add_device)
    a = sub.add_parser("run")
    a.add_argument("--simulate", action="store_true", help="run virtual collars instead of a base station")
    a.add_argument("--speed", type=float, default=1.0, help="simulator speed factor")
    a.add_argument("--sim-ids", type=int, nargs="*", default=None,
                   help="device ids to simulate (default: all registered; with --port: none, add them in the Lab)")
    a.add_argument("--port", default="", help="base station serial port, e.g. COM7 or /dev/ttyACM0")
    a.add_argument("--host", default="")
    a.add_argument("--http-port", type=int, default=0)
    a.set_defaults(fn=cmd_run)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main(sys.argv[1:])
