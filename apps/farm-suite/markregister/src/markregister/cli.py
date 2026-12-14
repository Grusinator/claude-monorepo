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


def tile_xy(lon: float, lat: float, z: int) -> tuple[int, int]:
    """Web Mercator tile numbers (the scheme {z}/{x}/{y} uses)."""
    import math

    n = 2**z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def check_orthophoto() -> int:
    from markregister.adapters import datafordeler
    from markregister.config import get_settings

    s = get_settings()
    if not s.datafordeler_api_key:
        print("MARKREGISTER_DATAFORDELER_API_KEY er ikke sat i .env.", file=sys.stderr)
        return 1
    x, y = tile_xy(9.5, 56.2, 15)  # countryside in central Jutland
    try:
        tile = datafordeler.orthophoto_tile(15, x, y, s.datafordeler_api_key)
    except datafordeler.DatafordelerError as e:
        print(
            f"Luftfoto virker ikke: {e} 401: nøglen er forkert, for ny (vent 15 min) "
            "eller har ikke adgang til GeoDanmark Ortofoto.",
            file=sys.stderr,
        )
        return 1
    if len(tile.content) < 500:
        print(
            f"Svaret er for lille til at være et luftfoto ({len(tile.content)} bytes).",
            file=sys.stderr,
        )
        return 1
    print(f"Luftfoto virker: {tile.media_type}, {len(tile.content)} bytes (felt 15/{x}/{y}).")
    return 0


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
    sub.add_parser(
        "tjek-luftfoto", help="Tjek at luftfoto fra Datafordeleren virker med API-nøglen"
    )
    imp = sub.add_parser(
        "import-afgroeder", help="Importér afgrødekoder (standard: SGAV's liste, der følger med)"
    )
    imp.add_argument("--fil", type=Path, help="CSV med kode;navn;gruppe;... (se data/)")
    sub.add_parser(
        "importer-forsoeg", help="Hent de økologiske sortsforsøg (Zenodo) ind i vidensbasen (V11)"
    )
    ob = sub.add_parser("opret-bedrift", help="Opret en ny bedrift (til en ny kunde)")
    ob.add_argument("--navn", required=True)
    ob.add_argument("--cvr")
    iv = sub.add_parser("inviter", help="Lav et invitationslink (virker én gang, i 7 dage)")
    iv.add_argument("--bedrift-id", type=int, required=True)
    iv.add_argument("--email", required=True)
    iv.add_argument("--rolle", default="ejer", choices=["ejer", "medarbejder", "konsulent"])
    sub.add_parser("hent-priser", help="Hent Danmarks Statistiks salgspriser på afgrøder (LPRIS11)")
    sub.add_parser(
        "hent-vejr", help="Hent vejrdata fra DMI for hver bedrift (første gang fra 2000)"
    )
    sub.add_parser(
        "hent-satellit",
        help="Hent satellitdata (Copernicus Sentinel) for hver bedrift (første gang fra 2024)",
    )

    mg = sub.add_parser(
        "lav-markgraenser",
        help="Tegn sæsonens markgrænser om ud fra markblokkene (uden --gem: vis kun)",
    )
    mg.add_argument("--saeson", type=int, required=True)
    mg.add_argument("--gem", action="store_true")

    rg = sub.add_parser(
        "rens-markgraenser",
        help="Fjern sømme og overflødige punkter i sæsonens markgrænser (uden --gem: vis kun)",
    )
    rg.add_argument("--saeson", type=int, required=True)
    rg.add_argument("--gem", action="store_true")
    vp = sub.add_parser(
        "vandingsplan",
        help="Hent DMI's vejr og regn vandingsplanen igen for alle bedrifter (P17)",
    )
    vp.add_argument("--saeson", type=int, default=None)

    args = p.parse_args(argv)

    if args.cmd == "ny-noegle":
        print(security.new_secret_key())
        return 0
    if args.cmd == "tjek-luftfoto":
        return check_orthophoto()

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
            elif args.cmd == "rens-markgraenser":
                from markregister import markgraenser

                lines = markgraenser.tidy(db, args.saeson, save=args.gem)
                for line in lines:
                    print(f"  {line}")
                print(f"{len(lines)} markgrænser {'renset' if args.gem else 'ville blive renset'}.")
                if args.gem:
                    db.commit()
            elif args.cmd == "lav-markgraenser":
                from markregister import markgraenser

                r = markgraenser.redraw(db, args.saeson, save=args.gem)
                print(f"{len(r.graenser)} markgrænser i {args.saeson}:")
                for g in r.graenser:
                    print(f"  {g}")
                if r.delt:
                    print("Dyrkningsområder, der skæres i markgrænsen: " + ", ".join(r.delt))
                if r.fjernet:
                    print(
                        "Marker uden markgrænse i år (historikken bevares): " + ", ".join(r.fjernet)
                    )
                if args.gem:
                    db.commit()
                    print(f"Gemt. {r.koersler_kopieret} planlagte kørsler kopieret.")
                else:
                    db.rollback()
                    print("Intet gemt (brug --gem).")
            elif args.cmd == "import-afgroeder":
                result = afgroeder.import_file(db, args.fil)
                db.commit()
                print(
                    f"{result.rows} afgrødekoder importeret "
                    f"({result.created} nye, {result.updated} opdateret)."
                )
            elif args.cmd == "hent-priser":
                from markregister import priser

                n = priser.fetch_public(db)
                db.commit()
                print(f"{n} månedspriser fra Danmarks Statistik er hentet.")
            elif args.cmd == "importer-forsoeg":
                from markregister import viden

                n = viden.import_zenodo(db)
                db.commit()
                print(
                    f"{n} forsøgsudbytter er i vidensbasen "
                    "(CC BY-NC 4.0: ikke til kommerciel brug)."
                )
            elif args.cmd == "opret-bedrift":
                from markregister import invitationer

                farm = invitationer.create_farm(db, args.navn, args.cvr)
                db.commit()
                print(f"Bedrift {farm.id} '{farm.navn}' er oprettet.")
                print(f"Invitér ejeren: markregister inviter --bedrift-id {farm.id} --email ...")
            elif args.cmd == "inviter":
                from markregister import invitationer
                from markregister.config import get_settings

                _, token = invitationer.invite(db, args.bedrift_id, args.email, args.rolle, None)
                db.commit()
                print("Send dette link (virker én gang, i 7 dage):")
                print(f"https://{get_settings().lan_host}/invitation/{token}")
            elif args.cmd == "hent-vejr":
                from sqlalchemy import select

                from markregister import vejr
                from markregister.db import use_farm
                from markregister.models import Bedrift

                for farm_id in db.scalars(select(Bedrift.id).order_by(Bedrift.id)).all():
                    use_farm(db, farm_id)
                    farm = db.get(Bedrift, farm_id)
                    try:
                        n = vejr.refresh(db, farm)
                        db.commit()
                        print(f"{farm.navn}: {n} vejrværdier hentet.")
                    except vejr.WeatherError as e:
                        db.rollback()
                        print(f"{farm.navn}: {e}", file=sys.stderr)
            elif args.cmd == "hent-satellit":
                from sqlalchemy import select

                from markregister import satellit
                from markregister.db import use_farm
                from markregister.models import Bedrift

                try:
                    adapter = satellit.make_adapter(get_settings())
                except satellit.NotConfigured as e:
                    print(e, file=sys.stderr)
                    return 1
                for farm_id in db.scalars(select(Bedrift.id).order_by(Bedrift.id)).all():
                    use_farm(db, farm_id)
                    farm = db.get(Bedrift, farm_id)
                    r = satellit.refresh(db, farm, adapter=adapter)
                    db.commit()
                    print(f"{farm.navn}: {r.billeder} nye dage.")
                    for f in r.fejl:
                        print(f"  {f}", file=sys.stderr)
                    if r.stoppet:
                        return 1
            elif args.cmd == "vandingsplan":
                from datetime import date

                from markregister import vandingsplan

                for line in vandingsplan.run_all(db, args.saeson or date.today().year):
                    print(line)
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
        except ValueError as e:  # invitationer.InvitationError
            print(f"Fejl: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
