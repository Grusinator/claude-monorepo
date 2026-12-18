"""Command line: `homelab-discovery propose ...` and `homelab-discovery serve ...`."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from homelab_discovery.proposal import Proposal, load_inventory, propose_all, write_proposal
from homelab_discovery.receiver import make_server


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="homelab-discovery")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("propose", help="turn received facts into inventory proposals")
    p.add_argument("--facts", type=Path, required=True, help="folder of <mac>.json from the Pi")
    p.add_argument("--inventory", type=Path, required=True, help="the inventory/ folder")
    p.add_argument("--hardware-md", type=Path, required=True, help="docs/hardware.md")
    p.add_argument("--facts-store", type=Path, help="where to keep facts (discovery/facts)")
    p.add_argument("--write", action="store_true", help="write files (default: dry run)")

    s = sub.add_parser("serve", help="run the facts receiver (on the Pi)")
    s.add_argument("--dir", type=Path, required=True, help="folder to store facts in")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--port", type=int, default=8081)
    return parser


def _read_facts(folder: Path) -> list[dict]:
    """Read every *.json file; raise ValueError naming the first broken file."""
    facts = []
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not a JSON object")
            propose_all([data], known={}, today=date.today())  # validates schema and MAC
        except (ValueError, KeyError) as e:
            raise ValueError(f"{path}: {e}") from e
        facts.append(data)
    return facts


def _print(proposal: Proposal) -> None:
    if proposal.status == "known":
        print(f"{proposal.mac}  known as {proposal.hostname}: nothing to do")
        return
    print(f"{proposal.mac}  NEW -> {proposal.hostname}")
    print(f"  roles:        {', '.join(proposal.roles)}")
    print(f"  install_disk: {proposal.install_disk or '(none: set by hand)'}")
    for warning in proposal.warnings:
        print(f"  WARNING: {warning}")
    print(f"  hardware.md:  {proposal.hardware_row}")


def _propose(args: argparse.Namespace) -> int:
    if args.write and args.facts_store is None:
        print("error: --write needs --facts-store", file=sys.stderr)
        return 2
    try:
        facts = _read_facts(args.facts)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    proposals = propose_all(facts, load_inventory(args.inventory), date.today())
    if not proposals:
        print(f"no facts in {args.facts}")
    for proposal in proposals:
        _print(proposal)
        if args.write and proposal.status == "new":
            try:
                written = write_proposal(
                    proposal, args.inventory, args.facts_store, args.hardware_md
                )
            except (FileExistsError, ValueError) as e:
                print(f"error: {proposal.hostname}: {e}", file=sys.stderr)
                return 1
            for path in written:
                print(f"  wrote {path}")
    if not args.write and any(p.status == "new" for p in proposals):
        print("\nDry run: nothing written. Add --write --facts-store <dir> to write.")
    return 0


def _serve(args: argparse.Namespace) -> int:
    args.dir.mkdir(parents=True, exist_ok=True)
    server = make_server(args.dir, args.host, args.port)
    print(f"listening on {args.host}:{args.port}, storing facts in {args.dir}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "propose":
        return _propose(args)
    return _serve(args)


if __name__ == "__main__":
    sys.exit(main())
