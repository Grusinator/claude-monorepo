"""Back up markregister: database, Caddy's CA and .env into one dated folder.

    uv run python scripts/backup.py                     # to ./backups, keep the newest 30
    uv run python scripts/backup.py --out D:\backup --keep 60

Copy the folder somewhere safe afterwards (another disk, encrypted cloud): it holds every key.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ops import APP_DIR, OpsError, backup  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", type=Path, default=APP_DIR / "backups")
    ap.add_argument("--keep", type=int, default=30, help="newest backups to keep (0 = keep all)")
    args = ap.parse_args()
    try:
        bundle = backup(args.out, keep=args.keep or None)
    except OpsError as e:
        print(f"Backup fejlede: {e}", file=sys.stderr)
        return 1
    print(f"Backup gemt: {bundle}")
    print(
        "Den indeholder alle nøgler (2FA og certifikater). "
        "Opbevar en kopi sikkert, fx på en krypteret disk."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
