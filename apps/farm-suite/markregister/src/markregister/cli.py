"""Command line for administration: `uv run markregister <command>`.

Passwords are always asked for interactively (never as arguments), so they do not end up
in the shell history.
"""

import argparse
import getpass
import io
import sys
from pathlib import Path

import qrcode
from sqlalchemy.orm import Session

from markregister import afgroeder, security, users
from markregister.db import get_engine


def _ask_password() -> str:
    while True:
        first = getpass.getpass("Kodeord (mindst 12 tegn): ")
        if problem := security.password_problem(first):
            print(problem)
            continue
        if getpass.getpass("Gentag kodeord: ") != first:
            print("Kodeordene er ikke ens.")
            continue
        return first


def _print_two_factor(tf: users.NewTwoFactor) -> None:
    qr = qrcode.QRCode(border=1)
    qr.add_data(tf.provisioning_uri)
    buf = io.StringIO()
    qr.print_ascii(out=buf, invert=True)
    print("\nScan QR-koden med en authenticator-app (fx Google Authenticator):\n")
    print(buf.getvalue())
    print(f"Eller indtast nøglen manuelt: {tf.totp_secret}\n")
    print("Gendannelseskoder. Gem dem et sikkert sted, hver kan bruges én gang:")
    for code in tf.recovery_codes:
        print(f"  {code}")
    print()


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="markregister", description="Administration af markregistret")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("opret-bruger", help="Opret en bruger med kodeord og 2FA")
    c.add_argument("--navn", required=True)
    c.add_argument("--email", required=True)
    for name, helptext in (
        ("deaktiver-bruger", "Spær en bruger og log alle sessioner ud"),
        ("aktiver-bruger", "Genaktivér en bruger"),
        ("ny-2fa", "Ny 2FA-nøgle og nye gendannelseskoder (fx ved mistet telefon)"),
        ("nyt-kodeord", "Sæt et nyt kodeord for en bruger"),
    ):
        sub.add_parser(name, help=helptext).add_argument("--email", required=True)
    sub.add_parser("ny-noegle", help="Generér en MARKREGISTER_SECRET_KEY til .env")
    imp = sub.add_parser(
        "import-afgroeder", help="Importér afgrødekoder (standard: SGAV's liste, der følger med)"
    )
    imp.add_argument("--fil", type=Path, help="CSV med kode;navn;gruppe;... (se data/)")

    args = p.parse_args(argv)

    if args.cmd == "ny-noegle":
        print(security.new_secret_key())
        return 0

    with Session(get_engine()) as db:
        try:
            if args.cmd == "opret-bruger":
                tf = users.create_user(db, args.navn, args.email, _ask_password())
                db.commit()
                print(f"Bruger {args.email} er oprettet.")
                _print_two_factor(tf)
            elif args.cmd == "deaktiver-bruger":
                users.set_active(db, args.email, False)
                db.commit()
                print(f"{args.email} er deaktiveret, og alle sessioner er logget ud.")
            elif args.cmd == "aktiver-bruger":
                users.set_active(db, args.email, True)
                db.commit()
                print(f"{args.email} er aktiveret.")
            elif args.cmd == "ny-2fa":
                tf = users.reset_two_factor(db, args.email)
                db.commit()
                print(f"Ny 2FA for {args.email}. Alle sessioner er logget ud.")
                _print_two_factor(tf)
            elif args.cmd == "import-afgroeder":
                result = afgroeder.import_file(db, args.fil)
                db.commit()
                print(
                    f"{result.rows} afgrødekoder importeret "
                    f"({result.created} nye, {result.updated} opdateret)."
                )
            elif args.cmd == "nyt-kodeord":
                users.set_password(db, args.email, _ask_password())
                db.commit()
                print(f"Nyt kodeord for {args.email}. Alle sessioner er logget ud.")
        except afgroeder.CropImportError as e:
            print(f"Importen er afbrudt, intet er gemt:\n{e}", file=sys.stderr)
            return 1
        except users.UserError as e:
            print(f"Fejl: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
