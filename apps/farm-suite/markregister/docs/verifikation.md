# Verifikation

Bevis for, at hver færdig opgave virker: hvilke tests der dækker acceptkriterierne, resultatet og screenshots.

## T0.1 Beslutningsnotater – færdig 2026-12-02
- [`decisions/001-eget-system.md`](../decisions/001-eget-system.md) og [`decisions/002-web-pwa.md`](../decisions/002-web-pwa.md)
  har sektionerne kontekst, beslutning, begrundelse, konsekvenser og alternativer.

## T0.2 App-skelet – færdig 2026-12-02

| Acceptkriterium | Dækket af | Resultat |
|---|---|---|
| `docker compose up --build` starter app og DB uden fejl | Manuelt: `docker compose up -d --build --wait` | Begge containere `Healthy` |
| `GET /health` → 200 `{"status":"ok","db":"ok"}` med DB | `tests/test_health.py::test_health_ok_when_db_up` + curl mod containeren | 200 |
| `GET /health` → 503 `"db":"error"` uden DB | `tests/test_health.py::test_health_503_when_db_down` + curl med DB stoppet | 503 `{"status":"degraded","db":"error"}` |
| Containeren kører som non-root | `tests/test_container.py::test_container_runs_as_non_root` (opt-in) + `docker compose exec markregister id -u` | uid 1000 |
| `.env` er ignoreret, `.env.example` dækker alle variabler | `tests/test_repo_hygiene.py` | grøn |
| `uv run pytest` er grøn i en ren checkout | Hele suiten | 6 passed (incl. container-test) på 5,6 s |

Forsiden (pladsholder, der viser hvad der kommer):

| Mobil (390 px) | Desktop |
|---|---|
| ![Forside mobil](screenshots/t0.2-forside-mobil.png) | ![Forside desktop](screenshots/t0.2-forside-desktop.png) |

## T0.3 Datamodel og migrationer – færdig 2026-12-02

| Acceptkriterium | Dækket af | Resultat |
|---|---|---|
| Upgrade opretter og downgrade fjerner kernetabellerne | `tests/test_models.py::test_upgrade_creates_and_downgrade_removes_core_tables` | grøn |
| Areal 100 × 1000 m = 10,00 ha, beregnet af DB | `test_area_is_computed_by_the_database` | grøn |
| Én version pr. mark pr. år | `test_one_version_per_field_and_year` | grøn (IntegrityError) |
| Ukendt afgrødekode afvises | `test_crop_choice_needs_a_known_crop_code` | grøn (IntegrityError) |
| Selvskærende polygon afvises | `test_invalid_geometry_is_rejected` | grøn (check-constraint) |
| Modeller og migrationer er ens | `test_models_match_migrations` | grøn. Fangede undervejs, at modellerne manglede de rumlige indeks. |
| Containeren migrerer ved opstart | `tests/test_container.py::test_container_migrates_database_on_start` (opt-in) | grøn. Fangede undervejs, at migrationerne ikke kom med i billedet. |

Hele suiten: 14 passed på 18 s (incl. container-tests). Der er ingen nye sider i T0.3, så ingen screenshots.
