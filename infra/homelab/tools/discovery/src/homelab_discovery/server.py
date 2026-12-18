"""Entry point on the Pi: one HTTP server for facts and PXE boot decisions.

    python3 -m homelab_discovery.server --facts-dir /var/lib/homelab-boot/facts \
        --config /etc/homelab-boot/config.json --state /var/lib/homelab-boot/state.json

Standard library only, so the Pi needs nothing beyond python3.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from homelab_discovery.boot import BootService
from homelab_discovery.receiver import make_server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="homelab-boot-server")
    parser.add_argument("--facts-dir", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True, help="config.json from Ansible")
    parser.add_argument("--state", type=Path, required=True, help="state.json (install progress)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args(argv)

    args.facts_dir.mkdir(parents=True, exist_ok=True)
    server = make_server(args.facts_dir, args.host, args.port, BootService(args.config, args.state))
    print(f"homelab boot server on {args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
