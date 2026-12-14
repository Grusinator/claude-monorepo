"""Restore markregister from a backup folder made by backup.py.

    uv run python scripts/restore.py backups\markregister-20261202-171500

This REPLACES the current database, Caddy's CA and .env (the old .env is kept as
.env.before-restore-<time>). You are asked to confirm unless --yes is given.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ops import OpsError, restore, verify  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("bundle", type=Path)
    ap.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = ap.parse_args()
    try:
        manifest = verify(args.bundle)
    except OpsError as e:
        print(f"Backuppen kan ikke bruges: {e}", file=sys.stderr)
        return 1
    total = sum(manifest["row_counts"].values())
    print(f"Backup fra {manifest['created']}, skema {manifest['schema_revision']}, {total} rækker.")
    if not args.yes:
        answer = input(
            "Det ERSTATTER den nuværende database, Caddys CA og .env. Skriv 'ja' for at fortsætte: "
        )
        if answer.strip().lower() != "ja":
            print("Afbrudt. Intet er ændret.")
            return 1
    try:
        counts = restore(args.bundle)
    except OpsError as e:
        print(f"Gendannelse fejlede: {e}", file=sys.stderr)
        return 1
    print(f"Gendannet. Rækker pr. tabel stemmer med backuppen ({sum(counts.values())} i alt).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
