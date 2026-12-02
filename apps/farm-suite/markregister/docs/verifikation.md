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

## T0.4 Login med kodeord + 2FA – færdig 2026-12-02

Alle acceptkriterier er dækket af `tests/test_auth.py` (32 tests) og `tests/test_display.py`.
Hele suiten: **56 passed** på 30 s, incl. container-tests. Login-flowet er også kørt i Edge mod den kørende container
(`scripts/screenshot_auth.py`, som opretter en midlertidig demobruger og sletter den igen bagefter).

| Acceptkriterium | Tests |
|---|---|
| Alt kræver login, undtagen `/health`, `/login` og `/static` | `test_pages_redirect_to_login_without_session`, `test_api_returns_401_without_session`, `test_public_paths_need_no_login`, `test_api_docs_are_not_public` |
| Kodeord uden kode giver ingen session | `test_correct_password_without_code_gives_no_session`, `test_wrong_totp_is_refused` |
| TOTP-kode kan ikke genbruges | `test_totp_code_cannot_be_reused` |
| Gendannelseskode virker én gang | `test_recovery_code_works_exactly_once` |
| Låsning 1 → 5 → 30 min, 429 også med korrekt kode | `test_lockout_escalates_1_5_30_minutes` (flytter uret), `test_correct_code_during_lockout_gives_429`, `test_unknown_users_are_locked_too` |
| Samme fejlbesked og < 50 ms forskel | `test_same_message_and_similar_time_for_unknown_user_and_wrong_password` |
| CSRF | `test_login_without_csrf_token_is_403`, `test_logged_in_post_without_csrf_token_is_403` |
| Cookie-attributter | `test_session_cookie_attributes` |
| Session fixation, kun hash gemt | `test_session_id_changes_at_login`, `test_only_a_hash_of_the_session_token_is_stored` |
| Log enheder ud, deaktiverede brugere | `test_revoking_a_session_logs_that_device_out`, `test_cannot_revoke_another_users_session`, `test_deactivated_user_is_refused_immediately` |
| Udløb efter 30/90 dage | `test_session_expires_after_30_idle_days`, `test_session_expires_after_90_days_even_when_used` |
| Kodeordsregler og lagring | `test_weak_passwords_are_refused`, `test_good_password_is_accepted`, `test_password_hash_is_argon2id`, `test_totp_secret_is_encrypted_at_rest` |
| Ingen hemmeligheder i logs | `test_no_secrets_in_logs` |
| Auditlog | `test_login_events_are_audited_with_the_user` |
| CLI | `test_cli_refuses_password_as_argument`, `test_cli_creates_user_with_prompted_password` |
| `.env` fra `.env.example` virker | `tests/test_repo_hygiene.py::test_settings_accept_a_full_env_file` (fangede en fejl undervejs) |

| | Mobil (390 px) | Desktop |
|---|---|---|
| Log ind | ![](screenshots/t0.4-login-mobil.png) | ![](screenshots/t0.4-login-desktop.png) |
| Forkert kodeord | ![](screenshots/t0.4-login-fejl-mobil.png) | ![](screenshots/t0.4-login-fejl-desktop.png) |
| 2FA-kode | ![](screenshots/t0.4-2fa-mobil.png) | ![](screenshots/t0.4-2fa-desktop.png) |
| Logget ind | ![](screenshots/t0.4-forside-mobil.png) | ![](screenshots/t0.4-forside-desktop.png) |
| Mine sessioner | ![](screenshots/t0.4-sessioner-mobil.png) | ![](screenshots/t0.4-sessioner-desktop.png) |

Kendt: IP-adressen på "Mine sessioner" er Dockers interne gateway (172.23.0.1). Den rigtige klient-IP kommer med T0.8, når Caddy
sender den videre, og appen stoler på den proxy.

## T0.8 HTTPS på det lokale wifi – færdig 2026-12-02

Hele suiten: **67 passed** (unit + container). End-to-end mod den kørende stak via wifi-adressen
(`$env:MARKREGISTER_E2E_URL="https://192.168.32.8"; uv run pytest tests/test_e2e.py`): **4 passed**.

| Acceptkriterium | Dækket af | Resultat |
|---|---|---|
| HTTPS via wifi-adressen med certifikat fra den lokale CA | `test_e2e.py::test_https_certificate_verifies_against_the_local_ca` (httpx verificerer mod CA'en, hentet over http som en telefon gør) | grøn |
| Login, service worker, installérbar, offline-side | `test_e2e.py::test_login_pwa_and_offline_in_edge`: Edge med mobil-viewport, stoler kun på serverens certifikat efter at have verificeret det mod CA'en, logger ind med kodeord + TOTP, tjekker `navigator.serviceWorker.ready`, `Page.getInstallabilityErrors == []` og slår nettet fra | grøn |
| http → https | `test_e2e.py::test_http_redirects_to_https` | 308 |
| Kun Caddy er eksponeret | `test_e2e.py::test_only_the_proxy_listens_on_the_network` | app og DB kun på 127.0.0.1 |
| Security headers, Host-tjek, PWA-filer | `tests/test_web_security.py` (13 tests) | grøn |
| En forkert hemmelig nøgle giver ikke serverfejl | `test_auth.py::test_wrong_secret_key_refuses_login_without_a_server_error` | 401 og en tydelig besked i loggen |

Fejl fundet undervejs:
- Browsere sender ikke SNI til en IP-adresse, så Caddy kunne ikke vælge certifikat (TLS "internal error"). Løst med `default_sni`.
- Caddys automatiske http→https-omdirigering ramte også hentning af CA-certifikatet. Løst ved at lade vores egen `:80`-blok omdirigere.
- Med en forkert `MARKREGISTER_SECRET_KEY` gav 2FA en serverfejl (500). Nu afvises login kontrolleret, og loggen fortæller, hvad der skal gøres.

**Manuel test på telefon (2026-12-02):** Android, Chrome, via wifi. Første forsøg gav "Accept the risk", fordi certifikatet
blev installeret som Wi-Fi-certifikat. Installeret som CA-certifikat åbner `https://192.168.32.8` uden advarsel.
[`telefon-opsaetning.md`](telefon-opsaetning.md) er opdateret med den faldgrube og med engelske menunavne.

| Logget ind via https://192.168.32.8 (mobil) | Uden net (mobil) | Uden net (desktop) |
|---|---|---|
| ![](screenshots/t0.8-https-forside-mobil.png) | ![](screenshots/t0.8-offline-mobil.png) | ![](screenshots/t0.8-offline-desktop.png) |

## T0.5 Backup og gendannelse – færdig 2026-12-02

| Acceptkriterium | Dækket af | Resultat |
|---|---|---|
| Backup → alle volumener slettet → gendannelse giver de samme rækketal | `tests/test_backup.py::test_backup_wipe_restore_round_trip` (opt-in, eget compose-projekt `mrbackuptest`) | grøn. Rækketal ens, delareal 3b igen 8,00 ha, CA-rodcertifikatet er det samme som før (telefonerne stoler stadig på serveren), `.env` er tilbage, og den gamle er gemt, `/health` ok |
| Navn med dato og tid | samme test | `markregister-YYYYMMDD-HHMMSS` |
| Beskadiget backup afvises før ændringer | `test_damaged_backup_is_refused_before_anything_changes`, `test_incomplete_backup_without_manifest_is_refused` | grøn, databasen er uændret |
| Oprydning | `test_prune_keeps_the_newest_complete_backups` | grøn, afbrudte backups (`.partial`) røres ikke |
| De rigtige data røres ikke af testen | Testen tjekker, at alle volumener, den sletter, hedder `mrbackuptest-*`. Efter kørslen: 0 `mrbackuptest`-volumener tilbage | ok |

Kørt mod den rigtige stak (kun læsning): `scripts/backup.py` gav `backups/markregister-20261202-172727` med 1 bruger,
10 gendannelseskoder, 27 audit-rækker, Caddys CA og `.env`. Hele suiten: 69 passed (+ 4 opt-in backup-tests grønne).

## T1.1 Import af afgrødekoder – færdig 2026-12-02

| Acceptkriterium | Dækket af | Resultat |
|---|---|---|
| Den medfølgende liste er SGAV's 2026-liste | `tests/test_afgroeder.py::test_bundled_list_is_sgavs_2026_list` | 320 koder. Stikprøver: 1 Vårbyg (korn), 31 Hestebønner (bælgsæd), 22 Vinterraps (olie), 256 Permanent kløvergræs (ikke i omdrift) |
| Import uden dubletter ved gentagelse | `test_import_creates_all_codes_and_is_idempotent`, `test_import_updates_changed_names` | 320 nye, derefter 0 nye / 320 opdateret |
| Fejl med linjenummer, intet gemt | `test_bad_lines_are_reported_with_line_number_and_nothing_is_saved` (5 slags fejl), `test_missing_columns_are_reported`, `test_cli_reports_bad_file_and_saves_nothing` | grøn |
| Kommandoen virker | `test_cli_imports_bundled_list` | grøn |
| Kørt på den rigtige database | Containerens opstart efter migration 0003 | `320 afgrødekoder importeret (320 nye, 0 opdateret)`. Backup taget lige før. |

Hele suiten: 80 passed. Der er ingen sider i T1.1, så ingen screenshots.
