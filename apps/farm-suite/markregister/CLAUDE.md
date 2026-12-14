# markregister

You are working on **markregister**, module 1 of farm-suite: a log of fields, strips (sub-areas),
crops and field work for a small Danish farm. Repo-wide rules are in the root `CLAUDE.md`;
`../CLAUDE.md` describes farm-suite. This file covers only this app.

Product spec: `README.md`. Backlog with acceptance criteria: `tasks.md`. Decisions: `decisions/`.
Proof that features work (tests run + screenshots): `docs/verifikation.md`.

## Stack

- Python 3.12, FastAPI, SQLAlchemy 2 + psycopg 3, PostgreSQL 16 + PostGIS (`postgis/postgis:16-3.5`)
- Server-rendered pages: Jinja2 (+ htmx and Leaflet when needed). Mobile first.
- uv for dependencies, pytest + httpx for tests, ruff, Playwright (with the installed Edge/Chrome) for screenshots
- Settings via `pydantic-settings`, environment variables prefixed `MARKREGISTER_`

## Layout

```
src/markregister/main.py      FastAPI app and routes
src/markregister/config.py    settings (env vars)
src/markregister/db.py        engine and session
src/markregister/web/         templates and static files
src/markregister/menu.py      the menu: groups and their tabs; every new page needs a place here (tests/test_menu.py)
src/markregister/adapters/    file formats and outside systems (geofil.py: field files)
src/markregister/marker.py    fields: import, listing per year
src/markregister/omraader.py  cultivation areas (dyrkningsområder): partition rule, split, merge, boundary changes
src/markregister/striber.py   area names and crops
src/markregister/inputs.py    input catalogue (seed, fertiliser, lime, products)
src/markregister/aktiviteter.py passes (kørsler): own surface, details per kind of work, planned/done, versions
src/markregister/plan.py      the planning page's rules: crops, passes on areas or a part, split/join (until sown)
src/markregister/goedning.py   fertiliser types, stock (lagerpost, shared by seed and products), amounts per ha / in total / kg N / seeds per m²
src/markregister/saasaed.py    seed types (crop codes with a default, variety, TKV, germination, catch crop or not); stock via goedning.stock
src/markregister/midler.py     other products (lime, compost, soil improvers): concentration, weight per unit, description
src/markregister/maskiner.py   tractors and implements, the standard list; a pass names its implement (aktivitet.redskab_id)
src/markregister/skabeloner.py templates: a crop's work steps, the standard ones, planning them on many areas at once
src/markregister/svoemmebaner.py the year wheel as swimlanes per field or machine (positions in percent, set by svoemmebaner.js)
src/markregister/spor.py       GPS tracks: points in (numbered batches, stored once), runs, covered surface = line buffered by width
src/markregister/drift.py      the Drift tab: planned work carried out with a track (surface clipped to the pass's areas)
src/markregister/markaar.py   field years: choosing a season's fields from reported fields (SGAV)
src/markregister/ejendom.py   farm, CVR, address, parcels, reported fields (SGAV, Datafordeler)
src/markregister/satellit.py  satellite data (V7): clusters of fields, PostGIS rasters per day, point series, field means with coverage
src/markregister/adapters/cdse.py Copernicus Data Space through openEO: Sentinel-2 bands and Sentinel-1 radar per cluster
tests/                        pytest; conftest creates the test DB markregister_test
scripts/screenshot.py         documentation screenshots to docs/screenshots/
compose.yaml                  app (127.0.0.1:8001), PostGIS (127.0.0.1:5433), Caddy (80/443, the only public part)
caddy/Caddyfile               HTTPS with Caddy's local CA, http->https, CA download at /markregister-ca.crt
```

## Commands (run from `apps/farm-suite/markregister`)

```powershell
docker compose up -d --wait markregister-db     # database for tests and local runs
uv sync
uv run pytest                                   # fast tests (needs the database)
$env:MARKREGISTER_DOCKER_TESTS=1; uv run pytest # also build the image and check it
uv run ruff check . ; uv run ruff format .
uv run uvicorn markregister.main:app --reload --port 8001
docker compose up -d --build --wait             # app + DB in Docker, http://localhost:8001
uv run python scripts/screenshot.py --url http://127.0.0.1:8001/ --name <task>-<page>
uv run python scripts/screenshot_auth.py        # login-flow screenshots (temporary demo user)
# Screenshots that create data run on a separate DEMO stack (own volumes, app on 127.0.0.1:8011):
docker compose -p mrdemo -f compose.yaml -f tests/compose.demo.yaml up -d --build --wait
uv run python scripts/screenshot_marker.py        # field import + list (uses docs/demo/demo-marker.zip)
docker compose -p mrdemo -f compose.yaml -f tests/compose.demo.yaml down -v   # demo volumes only
```

## Users and login (T0.4)

Every page needs a login: password + TOTP 2FA. Users are created from the command line; it asks for the password
and prints a QR code for the authenticator app plus 10 recovery codes:

```powershell
uv run markregister ny-noegle                       # once: put the output in .env as MARKREGISTER_SECRET_KEY
uv run markregister opret-bruger --navn "Anna" --email anna@example.com
docker compose exec markregister markregister opret-bruger --navn "Anna" --email anna@example.com  # same, in Docker
uv run markregister deaktiver-bruger --email ...    # also: aktiver-bruger, ny-2fa (lost phone), nyt-kodeord
```

Back up `MARKREGISTER_SECRET_KEY` together with the database: without it, every user needs `ny-2fa`.
Auth code: `auth.py` (routes, sessions, CSRF, lockout), `security.py` (hashing, TOTP, encryption), `users.py`, `cli.py`.

## HTTPS and phones (T0.8)

Phones use `https://<MARKREGISTER_LAN_HOST>` (set in `.env`, today the PC's wifi IP 192.168.32.8). Certificates come
from Caddy's own local CA; each phone trusts it once: `docs/telefon-opsaetning.md`. The CA key lives in the
`markregister-caddy-data` volume: back it up, or every phone must be set up again.

```powershell
$env:MARKREGISTER_E2E_URL="https://192.168.32.8"; uv run pytest tests/test_e2e.py   # e2e via the LAN address in Edge
```

- The app trusts `X-Forwarded-*` only from 172.16.0.0/12 (Docker's network, i.e. Caddy), and answers only to the host
  names in `MARKREGISTER_ALLOWED_HOSTS` + `MARKREGISTER_LAN_HOST` (others get 400).
- Docker Desktop on Windows hides client IPs: all phones appear as 172.23.0.1. Fine for the test phase.
- Later, with a real domain (T0.6): set `MARKREGISTER_LAN_HOST` to the domain name and replace `tls internal` with
  Let's Encrypt (DNS challenge, needs a DNS provider with an API and a Caddy build with its DNS module).

## Backup and restore (T0.5)

One backup = one folder in `backups/` (git-ignored): database dump, Caddy's data (the local CA the phones trust),
a copy of `.env` (the secret key that decrypts 2FA secrets) and `manifest.json` (row counts, SHA-256 per file).
It holds every key to the system: copy it to a safe place (another disk, encrypted cloud), not only this PC.

```powershell
uv run python scripts/backup.py                         # safe while the app runs; keeps the newest 30
uv run python scripts/restore.py backups\markregister-YYYYMMDD-HHMMSS   # REPLACES database, CA and .env
$env:MARKREGISTER_DOCKER_TESTS=1; uv run pytest tests/test_backup.py    # round trip on a throwaway stack
```

Automatic backup (approved by PO 2026-12-09): the Windows scheduled task "markregister backup" runs
`scripts/auto_backup.ps1` every night at 02:43 (or when the PC is on again), into `%USERPROFILE%\markregister-backups`,
outside the repo, keeping the newest 30; the log is `backup.log` there. `scripts/planlaeg_backup.ps1` registers it for the
checkout it lives in: run it again if production moves to another checkout.

The Docker volumes have fixed names (`markregister_markregister-*`), the same from the repo root and from this folder.
Never rename them, and never run `docker compose down -v` on the real stack.

## Map (T1.4)

`/kort`: Leaflet + Leaflet-Geoman, vendored in `src/markregister/web/static/vendor/` (see its README for versions and how
to update). Map logic is in `static/kort.js` (no inline scripts: the CSP forbids them). Background maps come from
`Settings.map_layers()`: OpenStreetMap always, and the orthophoto from Datafordeler when `MARKREGISTER_DATAFORDELER_API_KEY` is set.
The app fetches orthophoto tiles itself (`/kort/luftfoto/{z}/{x}/{y}`, `adapters/datafordeler.py`), so the key never reaches a
browser or a log. The CSP allows images from the app and OpenStreetMap only. Check the key with `uv run markregister tjek-luftfoto`.
A new Datafordeler key answers 401 now and then for a while; the adapter retries.

Lighter screenshots (no extra Docker stack): a separate demo database in the running server, the app with uvicorn.

```powershell
docker compose exec markregister-db createdb -U markregister markregister_demo
$env:MARKREGISTER_DATABASE_URL="postgresql+psycopg://markregister:markregister@127.0.0.1:5433/markregister_demo"
uv run alembic upgrade head; uv run markregister import-afgroeder
uv run uvicorn markregister.main:app --host 127.0.0.1 --port 8011     # in another terminal, same env var
uv run python scripts/screenshot_kort.py                               # refuses any database not named *_demo
docker compose exec markregister-db dropdb -U markregister --force markregister_demo
```

## Field work: passes and their history

- A pass (`aktivitet`) has its own surface (`geometri`, `flade_kilde`): a copy of the chosen areas, a drawn part, or later a
  GPS track. `aktivitet_omraade` (hectares per area) is worked out from it when registered. Details per kind of work are in
  1:1 tables (`aktivitet_jordbearbejdning`, `_saaning`, `_goedning` with kg N/P/K per ha, `_sproejtning`, `_hoest`).
- Planned work is changed freely. Done work is never overwritten: corrections are new versions (`erstatter_id`), cancellations
  keep the row. Database triggers (migrations 0011, 0012) refuse UPDATE/DELETE of done work, its areas, inputs and details,
  and of the audit log. Demo scripts therefore need a fresh `markregister_demo` database each run (drop and create).
- A planned pass can have a period (`dato` to `dato_til`); it is overdue only after the last day. Carrying it out clears `dato_til`.
- A new planned sowing needs seed (`plan.NEEDS_INPUT`); `aktiviteter.save` still takes one without, as old sowings may have none.
- Drift works offline: the service worker keeps `/drift` (network first) and its files; the copy is deleted on the login
  page. Recordings live in the phone's localStorage until sent (`mr-drift-optag`, queue `mr-drift-koe`).
  `tests/js/drift_harness.js` runs drift.js in Node (no browser) from `tests/test_drift_js.py`.
- Notes from the camera (D9) work offline too: `static/notekoe.js` (on every page) keeps them in IndexedDB (`markregister-noter`)
  until `POST /api/notater` has them, and fetches `/kamera` ahead into the service worker's cache. The phone's ids make sending
  twice harmless. `tests/test_kamera.py` runs it in Edge against a live server, with the real service worker.
- Areas that are split or joined are retired (`mark_version_id` empty, `nedlagt`), not deleted, when work points to them.
  An area with a done sowing is locked: split and join are refused.

## Satellite data (V7, migration 0039)

- `uv run markregister hent-satellit` or "Hent satellitdata" on Markdata (runs in the background). Needs
  `MARKREGISTER_CDSE_CLIENT_ID`/`_SECRET` (an OAuth client from dataspace.copernicus.eu) in `.env`. Only the fields'
  polygons go to Copernicus, never names. Free tier: 10,000 openEO credits a month; each run records its credits.
- Fields within 5 km form a cluster: one openEO batch job per cluster and source (S2, S1). Each day is one PostGIS
  raster (`satellit_billede`, 32-bit float bands, no data for clouds and outside the fields) on a fixed 10 m grid in
  EPSG:25832. The raster is built in Python (`satellit.to_raster`) and sent as WKB; migration 0039 adds a
  `bytea -> raster` cast, so no GDAL drivers are needed in the database. A season is the calendar year.
- `satellit_koersel.hentet` records how far each cluster was fetched; a changed boundary is a new cluster (hash),
  fetched from the start, and the old pictures are deleted.
- V7b (migration 0040): each Sentinel-2 day also stores a colour picture (`kilde = 'rgb'`, four 8-bit bands blue,
  green, red, near infrared on a fixed scale, 0 = no data). Layers "rgb" and "falsk" are drawn from it
  (`satellit.COLOURS`). `/bedrift/satellit` shows every field on one map (`farm_days`, `farm_picture`); the layer
  picker and opacity slider are in `_satlag.html`, and `satellit.js` serves both pages.
- A run commits at its start and after each job, so an interrupted run keeps what came home; each run fetches
  the last 3 days again (`REFETCH_DAYS`).
- Tests use a fake Copernicus (`tests/test_satellit.py`); nothing there touches the network.

## Plant recognition (D10, migration 0041)

- "Hvilken plante?" on a note with photos sends up to 5 of its photos (already EXIF-free) to Pl@ntNet
  (`adapters/plantnet.py`), only when pressed. Needs `MARKREGISTER_PLANTNET_API_KEY`; without it the button is hidden.
  The key is a query parameter, so the adapter never logs the URL or puts it in an error.
- The best 3 guesses are kept in `notat_artsbud` and replaced when asked again; an error keeps the old ones.

## Planning as one process (P10, migrations 0042–0046)

- `afgroedeprofiler.py`: 25 crop profiles. Each has an assumed N response curve (`Kurve`: quadratic-plateau,
  Mitscherlich or parabola) and an assumed price per farming form ("oeko"/"konv"). They are used when the farm has no
  price or yield of its own and are marked "antaget".
- `kvaelstofkurver.py` fits a curve to measured points with numpy (grid over the top/k, least squares for the rest).
  A saved curve (table `kvaelstofkurve`, per farm) replaces the assumed one. Page: `/viden/kvaelstofkurver`.
- `Bedrift.dyrkningsformer` (oekologisk/konventionel, plus regenerativ) chooses prices (`priser.farm_form`) and
  templates (`skabeloner.for_crop`).
- `Dyrkningsomraade.laast` overrides the default lock (perennials are locked); the optimiser keeps a locked area's crop.
- Machines: `kapacitet_ha_t`, `diesel_l_t` and `maskinstation_kr_ha`; `maskiner.hours_and_costs` falls back to
  `maskiner.PROPOSED`. `pris_kr_time` is the cost without diesel.
- Tillage has a kind (`TILLAGE_KINDS`, `aktivitet_jordbearbejdning.art`, `skabelon_trin.art`), defaulting from the
  machine's kind (`aktiviteter.ART_OF_KIND`).
- `bord.py` (`/plan/bord`, Afgrødeplan): the planning board, one row per dyrkningsområde grouped under its markgrænse
  (migration 0051, PO 2026-12-13). Per area: crop (own seed fills crop and variety), variety, irrigated, catch crop
  (name), kg N and the lock; per markgrænse: can be irrigated and mm. The draft travels in the form and is worked out at
  once on every change; `markplan.evaluate` works out the draft and the saved plan with one context, shown as + and −.
  A chosen kg N (`Dyrkningsomraade.planlagt_n_kg_ha`) moves the yield along the crop's curve; the quota follows the
  norm and is shared by area. Nothing is saved before "Gem i planen". `markplan.sync_field` keeps the markgrænse's
  irrigation and catch-crop flags as "any of its areas".
- The plan's unit is the dyrkningsområde: `markplan.Context.units`, choices keyed by area id, scenarios
  (`scenarie_mark.omraade_id`), the optimiser and `proces.template_choices` all work per area.
- `proces.py`: what the plan still misses (shown on Afgrødeplan and Driftsplan) and `make_field_plan`, which makes
  each area's passes from its crop's template ("Lav kørsler fra skabelonerne" on Driftsplan); steps already planned
  in the period are not made twice. The Oversigt page with five steps is gone (`/plan/trin` redirects to Afgrødeplan;
  table `plan_trin` is no longer used).

## Layout and saving in place (P11)

- `static/opdater.js` sends every form in `#indhold` with fetch and replaces `#indhold` (and `#sidetal`) with the
  answer's; then `mr:indhold` fires and the scripts in the page's `scripts` block run again. So page scripts must be
  safe to run twice: bind to elements in the content, not to `document`/`window` (or remove the listener). Put
  `data-fuld` on a form that should load a page as usual.
- A page with one row per field gets the map panel: add its path to `menu.KORTPANEL` and `data-marknr` to its rows.
- Menu (P12, PO 2026-12-13): Kør · Sæsonplan · Data · Ressourcer · Rapporter (`menu.py`). Sæsonplan's tabs follow the
  order the plan is made: Markår, Markgrænser, Dyrkningsområder (`/bedrift/tegn`), Afgrødeplan (`/plan/bord`),
  Driftsplan (`/plan`, plan.js; `/plan/saeson` redirects), Skabeloner. "Beregning pr. område" = `/bedrift/markplan`
  (read only). Afgrødeplan links to Kvælstofbalance, Sædskifte and Gemte scenarier.
- Messages: `mrBesked(text, kind)` in app.js shows a toast in `#beskeder`; `?besked=` and `[data-besked]` become toasts.
  Map legends: `mrSignatur`. Drawing (markgrænser, områder, parts of a pass): `static/tegn.js`.

## Markgrænse and dyrkningsområde (migrations 0047–0049, PO 2026-12-13)

- A markgrænse (`Mark`/`MarkVersion`) is the physical field, slow to change, with its own number and an alias; a
  dyrkningsområde (`Dyrkningsomraade`) is the season's piece inside it, with the crop, the passes and the reported
  field number (`indberetningsnr`, e.g. 5-0c). Areas may leave gaps, never overlap, and never cross markgrænser.
- A markgrænse is one connected piece: the database refuses a version with more than one polygon (0049);
  `markform.clean` joins pieces less than 1 m apart first. `markregister rens-markgraenser --saeson N [--gem]` removes
  seams and needless points from a season's boundaries (without `--gem` it only shows what it would do).
- Markblokke (0047) from Landbrugsstyrelsen are used only clipped to the farm's own parcels, as a starting point.

## Hydrants (migration 0050)

- Data → Hydranter (`/bedrift/hydranter`, `hydranter.py`, `hydrant_routes.py`): a point with a name and a note per
  hydrant, placed by tapping the map or with the phone's position ("Her"). Shown as a layer on Kort og liste.

## Mixtures and catch crops (P13, migration 0052)

- Ressourcer → Blandinger (`/blandinger`, `blandinger.py`, `blanding_routes.py`): a mixture is a seed (`input` type
  froe) with `froe_pr_m2` and parts in `blanding_del` (another seed and its share of the seeds). kg/ha per part =
  seeds/m² × share × TKV / 100 / germination; the mixture's TKV is the sum, so it is sown like any seed. An intercrop
  gets a fællesskema code (suggested, can be changed); a catch-crop mixture has none.
- Afgrødeplan lists intercrops under "Blandinger" (fills crop and variety) and catch-crop mixtures first among catch crops.
- `efterafgroeder.py`: last sowing day per catch crop (2026/27 rules, by words in its name; a mixture takes its parts'
  earliest), against the crop template's harvest window and next season's winter crop (destroyed 20/10 at the
  earliest). It only warns: from 2027 (UMR) catch crops are not a requirement. Decisions: `docs/status-p13.md`.
- P14 (migration 0053): a mixture is a proxy on the stock. `goedning.mixtures`/`expand` move its use to the parts by
  `blanding_del.vaegt_pct`; it has no stock row, a purchase or count on it is refused, `on_stock` is what can be
  mixed, `unit_price` the weighted price. Every part needs a TKV.
- P14: a catch crop takes `CATCH_CROP_EFFECT` kg N/ha (sand/ler, DCA rapport 174) off the leaching, times
  `efterafgroeder.timing` (late harvest × 0.45, before next year's winter crop × 0.5, cannot be sown: 0). The plan
  carries the catch crop's name (`evaluate(efter=…)`, `Context.catch_name`); its cost is own seed + sowing when
  priced. The optimiser chooses the catch crop by name (`optimering.catch_candidates`, `Option.efter_navn`).
  Decisions: `docs/status-p14.md`.
- P15 (migration 0054): manure has a kind (`input.husdyr_art`, `antagelser.MANURE_KINDS`; guessed from the name
  by `inputs.guess_kind`). `goedning.utilisation` is the type's own value, else `MANURE_UTILISATION[kind]` (the legal
  requirement, Oversigt 5.6). `goedning.manure_n_per_ha` (total N in the season's manure passes per ha of fields) picks
  `CATCH_CROP_EFFECT_HIGH` over `MANURE_HIGH_KG_N_HA` (`markplan.Context.manure_kg_ha`). Decisions: `docs/status-p15.md`.
- P16 (migration 0055): `vandingsbehov.py`. The water is not typed: the norm is vanding.py's balance run on the
  last `IRRIGATION_YEARS` ended seasons of DMI's 10 km grid for the field's cell, `IRRIGATION_DOSE_MM` each time the
  threshold is reached (crop Kc and root depth, soil mm/dm, place). `fetch_history` (button "Hent vejret fra DMI" on
  Afgrødeplan) fills `vejr_doegn`; without it `IRRIGATION_MM`, marked assumed. Cost = electricity (machine
  `effekt_kw`/`vand_m3_t`, else `IRRIGATION_KWH_PER_M3`, × `ELECTRICITY_KR_PER_KWH`) + the irrigator's hours ×
  price (else `IRRIGATION_KR_PER_MM_HA`); `markplan.Context.water_norm`, `FieldPlan.vanding_*`, `Result.vanding_*`.
  Template irrigation steps are left out of `bord.work` (no double count). "Kan vandes" is set on Markgrænser
  (`PUT /api/marker/{id}/vanding`, `markgraenser.set_irrigable`); the board only sets locks (`bord.apply_locks`).
  The board shows the N account (given, caught, leached, to the coast, both quotas) per area and in all
  (`Result.n_tildelt_kg`, `efterafgroede_kg`, `udvasket_kg`). Decisions: `docs/status-p16.md`.
- P17 (migration 0056): `vandingsplan.py`. One planned irrigation pass per expected irrigation of each irrigated
  area (norm count, median days of the past seasons, else the template window; in season the balance + forecast
  move them), queued on the one irrigator. `Aktivitet.vandingsplan_dato` marks the plan's own; a pass moved by
  hand is the user's and stays. `sync` is called by `proces.make_field_plan`, the Vanding fetch button,
  `markregister vandingsplan` and a morning thread (06:00, April–September, `MARKREGISTER_VANDINGSPLAN_AUTO`,
  off in tests). "I dag" shows moves (`vandingsplan.moved`). Decisions: `docs/status-p17.md`.

## Several farms (M10, migration 0017)

- The database keeps farms apart (row-level security). The web app connects as `markregister_app` (`SET ROLE`, not a
  superuser) and `auth.require_user` sets the active farm per request (`db.use_farm`, re-set after every commit).
  Migrations, the command line and the tests' own setup run as the owner and see every farm.
- Tables with the farm's data have `bedrift_id` (default `aktuel_bedrift()`) and a policy; child tables (areas, details,
  track points …) are visible through their parent. A new table with farm data needs a policy in its migration.
- Tests: the app runs as the app role (`app_engine` in conftest); `Session(app_db)` in a test is the owner.

## Definition of done for a task

1. Every acceptance criterion in `tasks.md` is covered by an automated test, or marked as a manual check with the result.
2. `uv run pytest` and `uv run ruff check .` are green.
3. Pages the task adds or changes have screenshots (mobile + desktop) in `docs/screenshots/`.
4. `docs/verifikation.md` has a section for the task: what was tested, the result, and the screenshots.
5. The task's criteria are ticked in `tasks.md`.

## Gotchas

- Use `127.0.0.1`, not `localhost`, in database URLs on Windows: `localhost` tries IPv6 first and hangs
  until it times out, because the database only listens on IPv4.
- Several files have Windows line endings (CRLF). Text replacements in scripts must handle `\r\n`; the Edit tool is safest.
- In Git Bash, Docker's credential helper is not on PATH: prepend `/c/Program Files/Docker/Docker/resources/bin`.
- The PC can run out of memory (commit charge) with Docker, browsers and a demo stack at once: argon2 and numpy then
  fail with "Memory allocation error". Stop the demo stack when done.
- The database password defaults to `markregister` for the test phase. The port is bound to 127.0.0.1 only.
  Set `MARKREGISTER_DB_PASSWORD` in `.env` before the app is exposed beyond the local network (T0.6).
