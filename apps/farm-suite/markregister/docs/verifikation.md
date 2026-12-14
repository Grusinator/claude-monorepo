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

## T1.2 Import af marker fra fil og T1.6 Markliste – færdig 2026-12-02

Hele suiten: **101 passed** på 19 s. Import- og listetests: `tests/test_marker_import.py` (21 tests). Testfilerne bygges i
testen (`tests/geofixtures.py`), så der ikke ligger binære filer i repoet.

| Acceptkriterium | Tests | Resultat |
|---|---|---|
| Shapefil-zip (25832) → marker med ét delareal hver | `test_shapefile_zip_gives_features_in_utm32`, `test_import_flow_creates_fields_with_one_sub_area_each` | 10 / 6 / 2,5 ha, delareal = mark |
| GeoJSON i WGS84, areal < 0,1 % afvigelse | `test_geojson_in_wgs84_is_reprojected_with_correct_area` | grøn |
| Reparation, ikke-flader, manglende nr., dubletter | `test_invalid_polygon_is_repaired_with_a_warning`, `test_line_is_not_a_field`, `test_rows_with_problems_are_shown_and_skipped` | 2 importeret, 4 sprunget over med begrundelse |
| Ingen stille overskrivning, striber røres ikke | `test_existing_fields_are_skipped_or_overwritten_never_silently`, `test_overwrite_does_not_touch_a_field_split_into_strips` | grøn |
| Afviste filer | `test_shapefile_without_prj_is_refused`, `test_zip_with_paths_outside_the_folder_is_refused` (3 varianter), `test_zip_without_map_data_or_with_two_datasets_is_refused`, `test_unknown_file_type_and_too_big_file_are_refused`, `test_bad_file_shows_message_on_upload_page` | grøn |
| Andre brugeres importer | `test_another_user_cannot_see_or_confirm_my_import` | 404, intet gemt |
| Markliste, sum, naturlig sortering | `test_field_list_shows_fields_and_total`, `test_empty_year_explains_how_to_get_fields` | grøn |
| GeoJSON-API | `test_field_api_returns_geojson_in_wgs84` | koordinater i Danmark, sum 18,5 ha |
| Ingen inline-scripts (CSP) | `tests/test_web_security.py::test_templates_have_no_inline_scripts_or_event_handlers` | Fangede undervejs `onchange=""` i skabelonerne, som CSP ville have blokeret |

Screenshots er taget på en separat demo-stak (`tests/compose.demo.yaml`, egne volumener) med `docs/demo/demo-marker.zip`
(5 opdigtede marker), så den rigtige database ikke fik demodata.

| | Mobil | Desktop |
|---|---|---|
| Upload | ![](screenshots/t1.2-upload-mobil.png) | ![](screenshots/t1.2-upload-desktop.png) |
| Forhåndsvisning | ![](screenshots/t1.2-forhaandsvisning-mobil.png) | ![](screenshots/t1.2-forhaandsvisning-desktop.png) |
| Resultat | ![](screenshots/t1.2-resultat-mobil.png) | |
| Markliste | ![](screenshots/t1.6-markliste-mobil.png) | ![](screenshots/t1.6-markliste-desktop.png) |

**Mangler:** et screenshot af den tomme markliste. Det taget kl. 17:44 viste ved en fejl en stak med data og er slettet.
Nye forsøg fejlede, fordi pc'en var løbet tør for hukommelse (commit 31,1 af 31,6 GB). Den tomme tilstand er dækket af
`test_empty_year_explains_how_to_get_fields`.

## T1.7 Delarealer som grundmodel – færdig 2026-12-02

`tests/test_delarealer.py` (16 tests). Hele suiten: **117 passed**. Der er ingen sider i T1.7, så ingen screenshots.

| Acceptkriterium | Tests | Resultat |
|---|---|---|
| Ny mark → ét delareal over hele marken | `test_new_field_gets_one_part_covering_it` | 10,00 ha / 10,00 ha |
| Huller, overlap og areal uden for marken > 0,01 ha afvises, små tegneunøjagtigheder accepteres | `test_a_clean_split_is_accepted`, `test_small_drawing_slack_is_accepted` (50 m²), `test_gaps_overlaps_and_spill_over_0_01_ha_are_refused` (4 varianter) | grøn |
| Ny opdeling gemmes, en ugyldig afvises og den gamle bevares | `test_replace_parts_stores_a_valid_split` (4 + 6 ha), `test_replace_parts_refuses_an_invalid_split_and_keeps_the_old`, `test_parts_need_distinct_names` | grøn |
| Ny grænse: ét delareal følger, flere beskæres, nyt areal tildeles nabo, delareal udenfor fjernes | `test_one_part_follows_the_new_boundary`, `test_several_parts_are_clipped_when_the_field_shrinks`, `test_new_land_goes_to_the_part_it_borders`, `test_a_part_outside_the_new_boundary_is_removed_with_a_warning` | Summen af delarealer = markens areal efter hver ændring |
| Delarealer med afgrøde beskyttes | `test_parts_with_a_crop_are_not_replaced`, `test_a_part_with_a_crop_cannot_vanish` | grøn |

## T1.4 Kortvisning og redigering – færdig 2026-12-02

`tests/test_kort.py` (19 tests). Hele suiten: **136 passed**.

| Acceptkriterium | Dækket af | Resultat |
|---|---|---|
| Marker vises med marknr | `scripts/screenshot_kort.py` i Edge: venter på 4 marker og tæller etiketter | 4 etiketter, mobil og desktop |
| Overlap > 1 % kræver bekræftelse | `test_field_overlapping_more_than_1_percent_needs_confirmation` (10 % → 409 med liste, intet gemt, gemmes efter bekræftelse), `test_tiny_overlap_from_drawing_is_accepted_without_question` (0,5 %) | grøn |
| Ret grænse: areal, delarealer, auditlog før/efter | `test_editing_a_boundary_updates_area_and_audits_before_and_after`, `test_editing_a_split_field_reports_what_happened_to_the_strips`, `test_editing_a_field_that_is_not_in_the_year_is_refused` | 10 → 12 ha, delareal fulgte med |
| Ny mark gemmes i UTM32 med ét delareal og auditlog | `test_drawn_field_is_saved_in_utm32_with_one_part_and_audited` | 10,00 ha efter WGS84 → UTM32 |
| Ugyldigt input, CSRF, login | `test_bad_input_is_refused` (3), `test_missing_field_number_is_refused`, `test_same_field_number_twice_in_a_year_is_refused`, `test_json_writes_need_the_csrf_header`, `test_writes_need_login` | grøn |
| 375 px uden vandret scroll | `scripts/screenshot_kort.py` måler `scrollWidth - innerWidth` | 0 px |
| Baggrundskort og CSP | `test_map_page_without_token_offers_openstreetmap_only`, `test_orthophoto_layer_comes_first_when_a_token_is_set`, `test_csp_allows_tiles_from_the_map_servers_only`, `test_vendored_libraries_are_served_by_the_app`, `test_tile_numbers_match_web_mercator` (mod pyproj), `test_orthophoto_check_needs_a_token` | grøn. OSM-fliserne indlæses i Edge gennem CSP'en. |

Fundet undervejs: Det forventede flisenummer i testen var regnet forkert i hovedet. Testen sammenligner nu med pyproj.
`.env.example` manglede kortindstillingerne (fanget af hygiejnetesten).

Screenshots er taget mod en separat demodatabase (`markregister_demo` i den kørende server, slettet bagefter) med appen
startet med uvicorn på port 8011. Det kræver meget mindre hukommelse end en ekstra Docker-stak. Markerne er opdigtede rektangler.

| | Mobil (375 px) | Desktop |
|---|---|---|
| Kort | ![](screenshots/t1.4-kort-mobil.png) | ![](screenshots/t1.4-kort-desktop.png) |
| Ret grænse | ![](screenshots/t1.4-ret-graense-mobil.png) | ![](screenshots/t1.4-ret-graense-desktop.png) |

**Ikke testet:** luftfoto fra Dataforsyningen (venter på token) og at tegne en ny polygon med musen i browseren. Selve
gemningen er testet via API'et.

## T1.9 Del en mark med en tegnet linje, og flet striber – færdig 2026-12-02

`tests/test_striber.py` (16 tests). Hele suiten: **152 passed**. Browsertest i Edge mod en demodatabase:
`scripts/screenshot_striber.py` tegner en linje over en mark på 14,40 ha, ser forhåndsvisningen
(`3a: 5,03 ha`, `3b: 9,37 ha`), gemmer (`Mark 3 er delt: 3a 5,03 ha, 3b 9,37 ha.`) og fletter tilbage (`Mark 3: 3 14,40 ha.`).

| Acceptkriterium | Tests | Resultat |
|---|---|---|
| En linje deler i to, flere linjer giver flere striber, summen er markens areal | `test_a_line_from_edge_to_edge_splits_in_two`, `test_several_lines_give_several_strips`, `test_a_bent_line_follows_the_real_boundary`, `test_splitting_again_divides_the_existing_strips` | 4 + 6 ha. 2 + 3 + 2 + 3 ha. |
| Linje der ikke krydser helt, eller en splint < 50 m², afvises | `test_a_line_that_stops_inside_the_field_is_refused`, `test_a_line_outside_the_field_is_refused`, `test_a_sliver_from_a_slip_is_refused`, `test_a_bad_line_gives_a_clear_message` | grøn |
| Linje snappet præcist til kanten virker | `test_a_line_snapped_exactly_to_the_edges_still_cuts` | Endeforlængelse på 2 m |
| Navne 3a, 3b … på tværs af linjen | `test_strips_are_named_in_order_across_the_line`, `test_an_unsplit_field_keeps_its_number_as_name` | grøn |
| Forhåndsvisning gemmer intet | `test_preview_shows_strips_and_saves_nothing` | grøn |
| Gem, auditlog, striber i API | `test_saving_a_split_stores_the_strips_and_audits` | grøn |
| Flet naboer, afvis ikke-naboer, flet alt → hel mark | `test_merging_neighbours_and_refusing_non_neighbours`, `test_merging_all_strips_gives_back_the_whole_field` | grøn |
| Striber med afgrøde beskyttes | `test_strips_with_a_crop_cannot_be_split_or_merged` | 409 "næste år" |
| Kortet viser striberne med navn | Browsertest: venter på `data-striber='2'` og tager screenshot | grøn |

Fundet undervejs: `PartitionError` er en `ValueError`, så fletning gav 422 i stedet for 409. Rækkefølgen af `except` er rettet.

| Forhåndsvisning | Delt | Flet |
|---|---|---|
| ![](screenshots/t1.9-del-forhaandsvisning-mobil.png) | ![](screenshots/t1.9-delt-mobil.png) | ![](screenshots/t1.9-flet-mobil.png) |

**Ikke testet:** snap med fingeren på en rigtig telefon. Snap er slået til med Geoman (25 px). Browsertesten tegner fra lige
uden for kanten og afhænger derfor ikke af snap.

## T1.10 Navngiv og vis striber og T2.1 Afgrøde pr. stribe – færdig 2026-12-02

`tests/test_markside.py` (16 tests). Hele suiten: **168 passed**. Screenshots fra Edge mod en demodatabase
(`scripts/screenshot_markside.py`, som fejler på andet end HTTP 200 og på vandret scroll).

| Acceptkriterium | Tests | Resultat |
|---|---|---|
| Marksiden viser striber med areal | `test_field_page_shows_each_strip_with_area` | grøn |
| Afgrøde, sort, rækkeafstand, efterafgrøde gemmes, ændres og fjernes, auditlog før/efter | `test_setting_a_crop_saves_it_and_audits_before_and_after`, `test_removing_a_crop` | grøn |
| Ugyldige værdier afvises på striben | `test_bad_crop_input_shows_a_message_on_the_strip` (5 varianter) | 422, intet gemt |
| Omdøb, og afvis dublet, tomt eller for langt navn | `test_renaming_a_strip`, `test_bad_strip_names_are_refused` (3) | grøn |
| En stribe kan ikke ændres via en anden marks adresse | `test_a_strip_of_another_field_cannot_be_changed_through_this_field` | 404 |
| Marklisten viser striber med afgrøde | `test_field_list_shows_strips_with_their_crops` | grøn |
| Kortet får afgrøde og gruppe, og de brugte afgrøder står først | `test_strips_api_has_crop_and_group_for_the_map`, `test_the_crop_picker_lists_used_crops_first` | grøn |

Fundet undervejs via screenshots:
- Footeren viste `v<…MarkVersion object…>`, fordi skabelonvariablen `version` overskrev appens versionsnummer. Variablen er
  omdøbt, og testen tjekker nu footeren.
- Marksiden var bredere end en mobil, fordi lange afgrødenavne i valgfeltet strakte formularen (grid-elementer krymper ikke
  under deres indhold). Rettet i CSS, og screenshot-skriptet fejler nu ved vandret scroll.

| | Mobil | Desktop |
|---|---|---|
| Markside | ![](screenshots/t2.1-markside-mobil.png) | ![](screenshots/t2.1-markside-desktop.png) |
| Markliste med striber | ![](screenshots/t1.10-markliste-mobil.png) | ![](screenshots/t1.10-markliste-desktop.png) |
| Kort farvet efter afgrøde | ![](screenshots/t2.1-kort-afgroeder-mobil.png) | ![](screenshots/t2.1-kort-afgroeder-desktop.png) |

## T1.5 Nyt år og T1.11 Opdeling følger med – færdig 2026-12-02

`tests/test_nyt_aar.py` (8 tests). Hele suiten: **176 passed**.

| Acceptkriterium | Tests | Resultat |
|---|---|---|
| 5 aktive og 1 inaktiv mark → 5 versioner med samme geometri | `test_active_fields_get_a_version_next_year_with_the_same_boundary` | Geometrien er identisk (WKT) |
| Idempotent | `test_running_it_again_changes_nothing` | 0 nye, 5 fandtes |
| Ændringer i 2028 rører ikke 2027 | `test_changes_next_year_do_not_touch_this_year` | Ny deling og ny grænse i 2028, 2027 er uændret |
| Behold opdeling (standard) eller hele marker, afgrøder kopieres ikke | `test_strips_come_along_by_default_but_crops_do_not`, `test_whole_fields_option_gives_one_strip_each` | 3a/3b i 2028 uden afgrøde |
| Siden og auditloggen | `test_list_offers_next_year_and_copies_with_the_chosen_strip_option`, `test_empty_year_offers_to_copy_from_the_year_before`, `test_copying_into_the_same_year_is_refused` | grøn |

| Formular (mobil) | Resultat (mobil) | Desktop |
|---|---|---|
| ![](screenshots/t1.5-opret-naeste-aar-mobil.png) | ![](screenshots/t1.5-naeste-aar-oprettet-mobil.png) | ![](screenshots/t1.5-opret-naeste-aar-desktop.png) |

## M3 del 1: T3.1 Inputkatalog, T4.1 Registrér arbejde, T4.6 Jordbearbejdning og såning – færdig 2026-12-02

Tests: `tests/test_aktiviteter.py` (19), `tests/test_log_sider.py` (9), `tests/test_display.py` (+5). Hele suiten: **209 passed**.
Browsertjek i Edge på 375 px mod en demodatabase (`scripts/screenshot_log.py`): registrerer en såning af hestebønner på 3a + 3b
(9,00 ha, 220 kg/ha = 1.980 kg) og tjekker, at der ikke er vandret scroll på nogen af siderne.

| Acceptkriterium | Tests | Resultat |
|---|---|---|
| Input af alle typer, reg.nr. kræves for midler, brugt input arkiveres | `test_inputs_of_each_type_can_be_created`, `test_plant_protection_product_needs_a_registration_number`, `test_used_input_is_archived_not_deleted`, `test_duplicate_active_input_is_refused`, `test_add_and_remove_inputs`, `test_plant_protection_without_reg_nr_is_refused_on_the_page` | grøn |
| 0,5 l/ha på 10 ha → 5,0 l, og 4,0 l på 8 ha → 0,5 l/ha | `test_dose_per_ha_gives_the_total_for_the_whole_field`, `test_total_on_part_of_the_field_gives_the_dose` | grøn. 8 ha fordelt 3,2 + 4,8 på striberne |
| For stort areal, sprøjtning uden middel, dosis og total der ikke passer | `test_area_larger_than_the_chosen_strips_is_refused`, `test_spraying_needs_a_plant_protection_product`, `test_dose_and_total_that_disagree_are_refused` | afvist |
| Fremtidig dato = advarsel | `test_a_future_date_is_a_warning_not_an_error` | grøn |
| Hvem gjorde det (fra T0.4), dobbelt indsendelse | `test_who_did_it_is_recorded`, `test_the_same_registration_sent_twice_is_saved_once`, `test_sending_the_same_form_twice_saves_once` | grøn |
| Jordbearbejdning: redskab, dybde, vender jorden | `test_tillage_needs_a_tool_and_ploughing_turns_the_soil`, `test_depth_outside_0_to_100_cm_is_refused`, `test_registering_tillage_on_one_strip` | Plov = vender, harve = vender ikke |
| Såning sætter afgrøden og bevarer efterafgrøden | `test_sowing_stores_seed_details_and_sets_the_crop_on_the_strips`, `test_sowing_with_seed_from_the_catalogue_sets_the_crop`, `test_seed_unit_must_be_known` | grøn |
| Fejl beholder det indtastede | `test_a_mistake_keeps_what_was_typed_and_saves_nothing` | grøn |
| Striber med arbejde kan ikke deles eller skæres væk | `test_strips_with_field_work_cannot_be_split_or_cut_away` | Ny regel, se nedenfor |

Fundet undervejs:
- **Deling af striber med registreret arbejde ville give en serverfejl.** Delingen sletter de gamle striber, og databasen
  blokerer (korrekt), fordi arbejdet peger på dem. Reglen fra T1.9 dækkede kun afgrøder. Nu afvises det med en forklaring.
- En testkørsel hang, fordi to fixtures låste hinanden (en åben transaktion og TRUNCATE). Testen er rettet.
- Tal vises nu i dansk format (220 kg/ha, 1.980 kg) i stedet for 220.0.

| Trin 1 | Såning (375 px) | Gemt | Log | Inputs |
|---|---|---|---|---|
| ![](screenshots/t4.1-trin1-mobil.png) | ![](screenshots/t4.1-saaning-mobil.png) | ![](screenshots/t4.1-gemt-mobil.png) | ![](screenshots/t4.1-log-mobil.png) | ![](screenshots/t3.1-inputs-mobil.png) |

Kun mobil-screenshots: siderne er de samme på desktop, bare bredere.

---

## Luftfoto fra Datafordeleren (2026-12-02)

Luftfotoet hentes nu fra Datafordeleren med bedriftens API-nøgle, gennem appen (`/kort/luftfoto/{z}/{x}/{y}`), så nøglen aldrig
når en browser. Kilderne, der er afprøvet, står i `decisions/003-datakilder.md`.

| Hvad | Hvordan | Resultat |
|---|---|---|
| Laget hedder "Luftfoto (Datafordeler)" og peger på appen, ikke Datafordeleren; nøglen står ikke i kortsiden | `test_orthophoto_layer_comes_first_and_goes_through_the_app`, `test_map_page_never_contains_the_key` | grøn |
| CSP tillader kun billeder fra appen og OpenStreetMap | `test_csp_allows_tiles_from_openstreetmap_and_the_app_only` | grøn |
| Ruten henter feltet med nøglen, kræver login og lader telefonen gemme det en uge; 404 uden nøgle, 502 ved fejl uden at vise nøglen | `test_orthophoto_tile_*` | grøn |
| Adapteren beder om det rigtige felt, prøver igen ved 401 (ny nøgle), opgiver ved 403 og skriver aldrig nøglen i fejl eller log | `test_adapter_*` | grøn |
| Den rigtige nøgle virker, også inde fra containeren | `markregister tjek-luftfoto`: `image/jpeg, 10790 bytes` | ok |
| Fliserne indlæses i Edge (375 px og pc) | `scripts/screenshot_kort.py`: 6 og 15 luftfoto-fliser indlæst, ingen vandret scroll | ok |

![Kort med luftfoto, pc](screenshots/t1.4-kort-desktop.png)
![Kort med luftfoto, mobil](screenshots/t1.4-kort-mobil.png)

Fuld suite: 216 passed, 8 skipped. Den rigtige app kører migration 0007 (sæson og dyrkningsområder) efter backup `markregister-20261202-224303`.

---

## B6 + B1 + B2: CVR, marker fra fællesskemaet og matrikler (2026-12-02)

Testene bruger optagede svar fra Landbrugsstyrelsen (2025 og 2026) og Datafordeleren (197 jordstykker), anonymiseret: CVR 12345678,
journalnumre udskiftet, koordinater flyttet 130 km mod syd (`tests/fixtures/`). Ingen test går på nettet.

| Hvad | Test | Resultat |
|---|---|---|
| SGAV-svar læses med æ/ø/å (serveren sender ISO-8859-1) og i EPSG:25832 | `test_sgav_fields_are_parsed_with_danish_letters_and_utm32` | grøn |
| Kun ét CVR pr. forespørgsel; alt andet end 8 cifre afvises (ingen indsprøjtning i filteret) | `test_sgav_asks_for_one_cvr_and_refuses_anything_else` | grøn |
| Jordstykker læses fra GML (akser: øst, nord), med ejerlav, matr.nr. og BFE | `test_parcels_are_parsed_from_gml` | grøn |
| Opslag på matrikelnummer bruger et sikkert filter; fejl viser aldrig nøglen; for store områder afvises | `test_parcel_lookup_by_number_uses_a_safe_filter`, `test_parcel_errors_never_show_the_key` | grøn |
| CVR findes ved et punkt på en mark (falder tilbage til sidste år) | `test_cvr_is_found_by_a_point_on_a_field`, `test_cvr_lookup_falls_back_to_last_year`, `test_cvr_lookup_by_point` | grøn |
| Hentede år gemmes som kopi; hentes de igen, erstattes de (ingen dubletter); et år uden data giver en besked | `test_reported_fields_are_copied_once_per_year` | grøn |
| "Vis" gemmer intet | `test_preview_saves_nothing` | grøn |
| 2026 bliver til 11 marker; 15-0 og 15-1 bliver én mark med to dyrkningsområder med hver sin afgrødekode | `test_import_makes_fields_seasons_and_areas_with_crops` | grøn |
| 2025 kobles til de samme marker (12-0 + 12-1 → mark 12), intet lægges ind to gange | `test_older_years_join_the_same_fields_and_nothing_is_imported_twice` | grøn |
| Matrikler hentes omkring markerne; dem, markerne dækker, er forvalgt; ny hentning bevarer brugerens valg | `test_parcels_are_fetched_around_the_fields_*`, `test_fetching_again_keeps_the_users_choice` | grøn |
| Siderne: gem navn/CVR med audit, hent → vis → læg ind, vælg jordstykker, tilføj på nummer, login kræves | `tests/test_bedrift_sider.py` (7 tests) | grøn |
| Ingen vandret scroll på 390 px; markerne tegnes oven på matriklerne | `scripts/screenshot_bedrift.py` (Edge) | ok |

![Bedrift, mobil](screenshots/b6-bedrift-mobil.png)
![Marker fra fællesskemaet: vis før import, mobil](screenshots/b6-faellesskema-preview-mobil.png)
![Markliste efter import, pc](screenshots/b6-markliste-2026-desktop.png)
![Ejendom og matrikler, pc](screenshots/b1-ejendom-desktop.png)

I demoen ligger markerne 130 km forkert i forhold til luftfotoet, fordi testdata er flyttet.

---

## Adresse, ejendom ud fra BFE, tryk på matrikler, marker pr. dyrkningsår (2026-12-02)

Bygget efter PO: jord kan være udlejet og indberettet af lejeren, så egne marker findes ikke kun via eget CVR.
Kandidatmarker for et år = marker under bedriftens CVR ∪ marker på ejendommens matrikler ∪ marker omkring adressen.
Ejendommen findes ud fra jordstykket på adressen og alle jordstykker med samme BFE-nummer.

Testene bruger `tests/fakes.py`: falske SGAV/Datafordeler/DAR, der anvender appens filtre (CVR, bbox, BFE, matr.nr., adresse) på
de optagede svar. Mark 15-0 og 15-1 er "udlejet" (andet CVR).

| Hvad | Test | Resultat |
|---|---|---|
| Adressesøgning: "markvej 7 haderslev" søger "Markvej 7," og filtrerer på bynavn; id'er valideres | `test_address_search_*`, `test_address_by_id_refuses_anything_but_an_id` | grøn |
| Adressen gemmes med punkt (slås op igen på serveren); kortene åbner ved adressen, senere ved markerne | `test_address_is_saved_with_its_point`, `test_maps_open_at_the_address_until_there_are_fields`, `test_address_is_searched_saved_and_maps_open_there` | grøn |
| Hele ejendommen ud fra adressen (samme BFE) | `test_the_whole_property_is_found_from_the_parcel_at_the_address`, `test_property_from_address_and_tapping_parcels` | grøn |
| Tryk på kortet: jordstykket lægges til, tryk igen fjerner det (uden ny forespørgsel); CSRF kræves | `test_tapping_a_parcel_*`, `test_tap_needs_the_csrf_token` | grøn |
| Kandidater: egne (CVR), på ejendommen (andet CVR) og i nærheden; søgningen holder sig inden for 1,5 km af adressen; at se gemmer ingen marker | `test_candidates_are_*`, `test_candidate_search_stays_near_the_farm` | grøn |
| En udlejet mark (15-0) lægges ind med sin delmark (15-1) som mark 15; anden gang: "findes allerede" | `test_a_let_out_field_is_added_with_its_sub_fields`, `test_season_fields_page_shows_candidates_and_adds_a_let_out_field` | grøn |
| Edge: tryk på 15-0, "Læg ind", ingen vandret scroll (390 px og pc) | `scripts/screenshot_bedrift.py` med `scripts/demo_server.py` | ok |

![Marker pr. dyrkningsår, pc](screenshots/b6-marker-pr-aar-desktop.png)
![Tryk på en udlejet mark, mobil](screenshots/b6-marker-pr-aar-popup-mobil.png)
![Lagt ind, mobil](screenshots/b6-marker-pr-aar-lagt-ind-mobil.png)
![Ejendom fundet ud fra adressen, pc](screenshots/b1-ejendom-fra-adresse-desktop.png)

---

## Bedrift: oversigt og markår (2026-12-03)

PO: for rodet. `/bedrift` er nu et oversigtskort over markåret (dropdown) med to knapper: **Opret nyt markår** og **Rediger markår**.
Alt andet (CVR, adresse, matrikler, masseimport) er skjult for nu; siderne findes stadig under `/bedrift/oplysninger`,
`/bedrift/ejendom`, `/bedrift/faellesskema` og `/bedrift/marker`, men linkes ikke.
Markår-editoren (`/bedrift/markaar/<år>`): vælg hvilket års indberettede marker der søges i, tryk marker til og fra på kortet
(valgte bliver grønne), filter "Vælg alle fra CVR", "Fravælg alle", **Gem**. Delmarker følger hinanden.

| Hvad | Test | Resultat |
|---|---|---|
| Kandidater i kortets udsnit, med gruppe (15-0 og 15-1 hører sammen) og om de allerede er valgt; udsnittet skal være zoomet ind | `test_candidates_in_the_view_*`, `test_the_view_must_be_zoomed_in` | grøn |
| Vælg alle fra et CVR; ugyldigt CVR afvises | `test_select_all_from_a_cvr` | grøn |
| Gem lægger marker med delmarker ind i markåret (fx 2027 ud fra 2026's grænser); gem igen lægger intet ind | `test_saving_adds_*`, `test_saving_twice_adds_nothing` | grøn |
| Fravalg fjerner marken fra markåret; en mark uden andre år slettes; ældre år bevares; mark med markarbejde fjernes ikke | `test_deselecting_*`, `test_older_seasons_*`, `test_a_field_with_field_work_is_not_removed` | grøn |
| Sider: tom oversigt, opret nyt markår → editor → API → oversigt med kort; fejl; CSRF | `test_overview_*`, `test_create_a_field_year_*`, `test_editor_api_errors`, `test_saving_needs_the_csrf_token` | grøn |
| Edge (390 px og pc): vælg alle fra CVR (10), tryk den udlejede 15-0 til (12), gem, oversigt | `scripts/screenshot_markaar.py` med `scripts/demo_server.py` | ok |

![Oversigt, pc](screenshots/markaar-oversigt-desktop.png)
![Opret nyt markår, mobil](screenshots/markaar-ny-mobil.png)
![Editor, mobil](screenshots/markaar-editor-mobil.png)
![Valgte marker, pc](screenshots/markaar-editor-valgt-desktop.png)

### Rettelse samme dag: valg på stribeniveau, Gem øverst

PO: "det virker som om marker ikke bliver gemt", "vælg marker på delniveau", "flyt gem op". Årsag: bedriftens marker er indberettet
som striber (`5-0`, `5-0a1` … `5-11`, `901-1`, `901-7a`), og et tryk valgte alle striber med samme hovednummer. Lå der allerede et
område i markåret på samme jord, blev gruppen sprunget over uden besked. Nu vælges hver stribe for sig; valgte striber med samme
hovednummer bliver dyrkningsområder i én mark (en senere valgt stribe kommer ind i den eksisterende mark); fravalg fjerner kun den
stribe; det, der ikke gemmes, står i beskeden ("Ikke lagt ind: …"). Gem-linjen står over kortet.

| Hvad | Test | Resultat |
|---|---|---|
| Kun den valgte stribe lægges ind; en senere valgt stribe kommer ind i samme mark | `test_each_strip_is_chosen_on_its_own_and_joins_its_field` | grøn |
| 5-0, 5-0a1 og 5-3 bliver én mark 5 | `test_strips_with_letters_share_a_field_by_main_number` | grøn |
| Det, der ikke gemmes, siges | `test_what_is_not_saved_is_said` | grøn |
| Fravalg af én stribe beholder resten af marken (mindre areal) | `test_deselecting_one_strip_keeps_the_rest_of_the_field` | grøn |

![Gem over kortet, pc](screenshots/markaar-editor-valgt-desktop.png)

---

## Plan: afgrøder, planlagt markarbejde, del og saml (2026-12-03)

`/plan?aar=` (også "Planlæg <år>" på bedriftens oversigt og "Plan" på forsiden). Tryk områder til på kortet (blå kant = valgt),
og brug værktøjslinjen: **Afgrøde**, **Jordbearbejdning**, **Gødning**, **Sprøjtning**, **Høst**, **Andet arbejde** (med dato),
**Del område** (tegn en linje med snap), **Saml til ét område** (naboområder i samme mark), **Saml til én mark** (flere marker,
alle områder beholdes). Planlagt arbejde står i en liste efter dato og kan slettes. Områder med markarbejde (planlagt eller udført)
deles og samles ikke; områder, der kun har en afgrøde, kan, og stykkerne beholder afgrøden. Ny arbejdstype: høst (migration 0010).

| Hvad | Test | Resultat |
|---|---|---|
| Afgrøde på flere områder i flere marker | `test_crop_for_several_areas_in_several_fields` | grøn |
| Planlagt jordbearbejdning: én opgave pr. mark; plov vender jorden; redskab kræves | `test_planned_tillage_*` | grøn |
| Gødning og sprøjtning kræver det rigtige input og en dosis | `test_fertiliser_and_spraying_need_the_right_input` | grøn |
| Høst med dato; listen er sorteret efter dato | `test_harvest_is_planned_*` | grøn |
| Planlagte opgaver kan slettes (blødt), udført arbejde ikke | `test_a_planned_task_can_be_deleted_but_not_done_work` | grøn |
| Del: kun det valgte område, stykkerne beholder afgrøden, opdelingen dækker stadig marken | `test_splitting_an_area_keeps_*`, `test_an_area_with_planned_work_is_not_split` | grøn |
| Saml områder (kun naboer i samme mark) og saml marker (områder, afgrøder og arbejde følger med) | `test_merging_*`, `test_joining_fields_*` | grøn |
| Siden og API'et: værktøjer, afgrøde, gødning, høst, liste, slet, fejlbeskeder, del → saml, CSRF, auditlog | `tests/test_plan_sider.py` (6 tests) | grøn |
| Edge (390 px og pc): gødningsformular med kun de relevante felter, del med forhåndsvisning af stykkerne | `scripts/screenshot_plan.py` med `scripts/demo_server.py` | ok |

![Plan med gødningsformular, mobil](screenshots/plan-goedning-mobil.png)
![Del et område, pc](screenshots/plan-del-desktop.png)
![Plan, pc](screenshots/plan-desktop.png)

---

## Plan kan rettes, udført arbejde overskrives aldrig (2026-12-03)

Beslutning (PO): planen er en hensigt og rettes frit (auditloggen gemmer før/efter). Udført arbejde er dokumentation:
**Udfør** gør en planlagt opgave til udført (samme række, rigtig dato og dosis); derefter laver **Ret** en ny version, der
erstatter den gamle (`erstatter_id`, `erstattet`, valgfri begrundelse), og **Annullér** beholder rækken med en begrundelse.
Databasen håndhæver det med triggers (migration 0011): udført arbejde, dets områder og input kan hverken ændres eller slettes,
og auditloggen kan kun skrives til. Eneste undtagelse: en slettet bruger fjernes (sættes tom), men kan aldrig skiftes ud.
"Hvornår det skete" er datoen; "hvornår vi vidste det" er oprettelsestidspunktet og kæden af versioner.

| Hvad | Test | Resultat |
|---|---|---|
| Planlagt arbejde rettes direkte (dato, dosis, mængde regnes om) | `test_planned_work_is_simply_changed` | grøn |
| Udfør: samme række bliver udført; ikke i fremtiden; ikke to gange; kan ikke længere rettes direkte | `test_carrying_out_turns_the_same_row_into_done_work` | grøn |
| Ret udført: ny version, den gamle uændret; "intet er ændret"; kun den nyeste kan rettes; kæden af versioner | `test_correcting_done_work_makes_a_new_version_and_keeps_the_old` | grøn |
| Annullér kræver begrundelse og beholder rækken | `test_cancelling_keeps_the_row_with_a_reason` | grøn |
| Databasen afviser ændring og sletning af udført arbejde, dets områder og input, og ændring af auditloggen | `test_the_database_refuses_to_rewrite_done_work`, `test_the_audit_log_can_only_be_added_to` | grøn |
| En slettet bruger fjernes fra historikken, men kan ikke udskiftes | `test_a_deleted_user_is_only_emptied_from_history` | grøn |
| Siden: Udfør/Ret/Slet på planlagt, Ret/Annullér på udført, "rettet · 2 versioner", annulleret med grund, auditlog | `test_edit_carry_out_correct_and_cancel` | grøn |
| Edge (390 px): Udfør-formular, rettelse med begrundelse, lister som kort med alle knapper synlige | `scripts/screenshot_plan.py` | ok |

![Ret udført arbejde, mobil](screenshots/plan-rettelse-mobil.png)
![Planlagt og udført arbejde, mobil](screenshots/plan-historik-mobil.png)

### Kortudsnittet følger med (2026-12-03)

PO: "når jeg skifter år så følger viewet ikke med". Kortene (oversigt, plan, markår, kort) husker nu udsnittet i fanen (`window.mrKortvisning` i `app.js`) og zoomer kun til markerne første gang. Tjekket i Edge med `scripts/check_kortvisning.py`: plan 2027 (zoom 17 på mark 15) → plan 2026 → oversigt 2026, samme midtpunkt og zoom. Samtidig: service workeren henter `app.css` fra nettet først (før: den gemte kopi først, så telefoner kunne køre med gammelt layout); cachen hedder nu `markregister-v2`.

### Menu og bredt layout (2026-12-03)

PO: en menubjælke (☰ med dropdown på mobil, i toppen på pc), og bedre udnyttelse af brede skærme ("curve screen") med kort på
den ene side og formularer på den anden. Menuen (Marker, Plan, Kort, Log, Gødning og frø, bruger, Log ud) ligger i `base.html`
og bruger `<details>`, så den virker uden JavaScript. Fra 1100 px står kortet til venstre (fast, fylder skærmhøjden) og værktøjer,
formularer og lister til højre på oversigten (med markliste), planen, markår-editoren og kortet. På mobil er rækkefølgen uændret.
Alle tests grønne (294). Skærmbilleder: `scripts/screenshot_layout.py` (2560 × 1080, 1440 × 900 og 390 px), ingen vandret scroll.

![Plan på bred skærm](screenshots/layout-plan-bred.png)
![Oversigt med markliste, pc](screenshots/layout-oversigt-pc.png)
![Menu på mobil](screenshots/layout-menu-mobil.png)

---

## Kørsler med egen flade, detaljer pr. arbejde, "kun en del", lås efter såning, nye formularer (2026-12-03)

PO: arbejde på en del af et område (fx gødning på halvdelen) uden at dele området; deling kun ved planlægning og udført
såning; individuelle formularer for gødning, sprøjtning, jordbearbejdning osv.; en kørsel-tabel med detaljetabeller; enklere GUI.

- **Datamodel (migration 0012):** `aktivitet` har sin egen flade (`geometri`) og kilde (`omraader`/`tegnet`/`spor`).
  Detaljer pr. slags arbejde i egne 1:1-tabeller; gødning gemmer kg N, P og K pr. ha som de var ved registreringen.
  Eksisterende kørsler fik deres områders flade og detaljer flyttet over. Låsen dækker også detaljetabellerne.
- **Kun en del:** en midlertidig kopi af de valgte områder deles med en linje; de valgte stykker bliver kørslens flade.
  Kørslen peger stadig på området med det areal, der blev kørt; dosis × areal giver mængden.
- **Lås:** et område med udført såning kan ikke deles eller samles. Før det: planlagt arbejde følger med til de nye områder,
  udført arbejde bliver på det gamle område, som lægges ned (ikke slettes).
- **GUI:** værktøjslinjen er "Kørsel ▾" (jordbearbejdning, gødning, kalk, sprøjtning, såning, høst, andet), "Afgrøde",
  "Opdeling ▾". Én formular pr. slags arbejde med planlæg/udført, dato, "Hvor: hele / kun en del". Udfør, Ret og rettelse
  bruger samme formular. Lister som kort. Statiske filer sendes med `Cache-Control: no-cache`.

| Hvad | Test | Resultat |
|---|---|---|
| Gødning på halvdelen: 2,4 af 4,8 ha, 720 kg, 81 kg N og 12 kg K pr. ha, stadig koblet til området | `test_fertiliser_on_half_an_area_gives_half_the_hectares_and_kg_n` | grøn |
| Et tegnet stykke skal ligge i de valgte områder; et stykke over to marker giver én kørsel pr. mark, det rører | `test_a_drawn_part_must_lie_in_the_chosen_areas`, `test_a_part_across_two_fields_*` | grøn |
| Udfør på en del; ret tilbage til hele området (ny version) | `test_carrying_out_on_only_part_of_the_planned_area` | grøn |
| Deling: planlagt arbejde flytter med, udført arbejde bliver på det nedlagte område | `test_planned_work_follows_a_split_and_done_work_keeps_the_old_area` | grøn |
| Et sået område er låst (del og saml afvises), og såningen satte afgrøden | `test_a_sown_area_is_locked` | grøn |
| API: midlertidige stykker (`/udsnit`), kørsel på en del registreret som udført, detaljer for jordbearbejdning, såning og høst | `test_slices_*`, `test_details_of_each_kind_are_saved`, `test_one_form_per_kind_of_work` | grøn |
| Statiske filer revalideres hver gang | `test_scripts_and_styles_are_revalidated_every_time` | grøn |
| Edge: menu, gødningsformular med kg N, kun en del (1 af 2 stykker, 1,31 ha), del område, udfør og ret (mobil og pc) | `scripts/screenshot_plan.py` | ok |

Fuld suite: 303 passed, 8 skipped. Modeller og migrationer stemmer (`alembic check`).

![Menuen Kørsel](screenshots/plan-menu-desktop.png)
![Kun en del: gødning på det ene stykke](screenshots/plan-kun-en-del-desktop.png)
![Plan med lister som kort](screenshots/plan-desktop.png)

---

## Gødning: typer, standardtyper, lager, og mængde som kg/ha, i alt eller kg N/ha (2026-12-03)

PO: standardmodeller for gødning (NPK osv.), husdyrgødning, lager (hvad der er på lager og spredt), en separat side,
og i planen en mængde der kan angives pr. ha, i alt eller som kg N pr. ha og omregnes.

- **Side `/goedning`** (menuen "Gødning"): gødningstyper med indhold (handelsgødning i % N-P-K-S, husdyrgødning i kg pr. t
  med N-udnyttelse), oprettet fra 17 standardtyper med typiske værdier, der rettes efter faktura eller analyse.
  Lager: køb, egen produktion, optælling (gemmes som forskellen) og andet; "på lager" = tilgang minus udført spredning;
  planlagt forbrug og "efter plan" vises for sig (rødt, hvis planen bruger mere end der er); spredt i den valgte sæson.
- **Plan:** gødningsformularen viser lagerbeholdningen ved hver gødning; mængden angives pr. ha, i alt eller kg N pr. ha og
  vises samtidig de andre veje (dosis, i alt på arealet, kg N/P/K pr. ha, lager). Serveren omregner til dosis pr. ha
  ud fra arealet, også ved "kun en del" og ved Udfør/Ret. Migration 0013: `input.s_pct`, `udnyttelse_pct`,
  typen `husdyrgoedning`, tabellen `lagerpost`. m³ gylle regnes som 1 t.

| Hvad | Test | Resultat |
|---|---|---|
| Husdyrgødning gives i kg pr. t og gemmes som %; indhold vises på dansk | `test_manure_is_given_in_kg_per_t_and_kept_as_percent` | grøn |
| Alle standardtyper kan oprettes | `test_every_standard_type_can_be_created` | grøn |
| Mængde tre veje: 300 kg/ha = 1.440 kg på 4,8 ha = 81 kg N/ha (NS 27); 100 kg N/ha = 20 t kvæggylle; ingen N → fejl | `test_amounts_given_three_ways_give_a_dose_per_ha` | grøn |
| I alt over to marker fordeles efter areal; kg N/ha på en del af området | `test_a_total_over_two_fields_is_spread_by_area`, `test_kg_n_per_ha_on_a_part` | grøn |
| Lager: køb, planlagt (ikke fratrukket), udført (fratrukket), optælling som forskel | `test_stock_purchases_planned_spread_and_counts` | grøn |
| Sider: typer, lagerposter (også "1.500"), slet, menu; planformular med lager og kg N, Udfør med i alt | `test_fertiliser_page_*`, `test_plan_form_offers_fertiliser_with_stock_and_kg_n` | grøn |
| Edge: gødningssiden (mobil og pc), kvæggylle 100 kg N/ha → 20 t/ha, 156 t på 7,8 ha, lager 850 t | `scripts/screenshot_goedning.py` | ok |

Fuld suite: 311 passed, 8 skipped.

![Gødning og lager, pc](screenshots/goedning-desktop.png)
![Gylle angivet som kg N pr. ha, mobil](screenshots/plan-gylle-kg-n-mobil.png)

---

## Såsæd, maskiner og udfør på en del (2026-12-03)

PO: "gør det samme med såsæd. drop midler for nu", en formular med maskiner (plov osv. med dybde, kørehastighed og andre
indstillinger), og når man udfører arbejde på et delområde, skal det knytte sig til det planlagte i stedet for at tegne linjen igen.

- **Side `/saasaed`** (menuen "Såsæd"): såsæd med afgrøde, sort, tusindkornsvægt (TKV) og spireevne; lager som gødning.
  Såningsformularen vælger såsæd fra lageret, udfylder afgrøde og sort, og udsæden angives i kg/ha, kg i alt eller frø/m²
  (kg/ha = frø/m² × TKV / 100). Udsæden bliver en inputlinje på kørslen, så lageret tælles ned, når såningen er udført.
- **Side `/maskiner`** (menuen "Maskiner"): traktorer og redskaber med slags, arbejdsbredde, dybde, vender jorden, hastighed og note.
  Kørselsformularerne viser maskiner, der passer til arbejdet; valget udfylder dybde og "vender jorden". Kørslen gemmer maskinen
  (`aktivitet.redskab_id`, låst af triggeren på udført arbejde); ændres maskinen senere, beholder kørslerne deres egne værdier.
  En brugt maskine skjules i stedet for at blive slettet.
- **Udfør på en del:** "Hvor" viser "Som planlagt: kun en del (x ha)", det planlagte stykke vises på kortet, og vælges
  "Kun en del", er kortets stykker skåret langs det planlagte stykke, som er valgt på forhånd. En ny linje skærer videre.
- Sprøjtning og "Frø og midler" er taget ud af menuerne; kalk oprettes nu på Gødning-siden. Migration 0014.

| Hvad | Test | Resultat |
|---|---|---|
| Maskiner: tjek af værdier, plov vender jorden, filtrering pr. arbejde | `test_machine_settings_are_checked_and_a_plough_turns_the_soil` | grøn |
| Kørsel med maskine tager dybden; en dybde på kørslen vinder; maskinen ændres senere uden at røre kørslen; brugt maskine skjules | `test_a_pass_with_a_machine_takes_its_depth_and_keeps_it` | grøn |
| Rettelse skifter maskine som ny version; `redskab_id` på udført arbejde kan ikke ændres i databasen | `test_a_correction_can_change_the_machine_and_done_work_keeps_its_own` | grøn |
| 350 frø/m² × TKV 48 = 168 kg/ha; uden TKV → fejl | `test_seed_rate_as_seeds_per_m2_needs_the_thousand_grain_weight` | grøn |
| Såning med såsæd: afgrøde, sort og kg/ha gemmes, lager planlagt og brugt, afgrøden sættes ved udført | `test_sowing_with_seed_from_stock_sets_crop_rate_and_uses_the_stock` | grøn |
| Sider: maskiner (tilføj, ret med audit før/efter, fjern), såsæd (type, lager), planformularer med maskine og såsæd | `test_machines_page_add_edit_remove`, `test_seed_page_types_and_stock`, `test_plan_form_offers_machines_and_seed` | grøn |
| Udfør på en del: stykker skåres langs det planlagte (markeret), en linje skærer videre, udført som planlagt beholder fladen | `test_carrying_out_a_part_starts_from_the_planned_part` | grøn |
| Migration 0014 ned og op igen; `alembic check` | manuelt | ok |
| Edge (mobil og pc): sider, såning 350 frø/m² → 168 kg/ha, maskine → dybde 8 cm, Udfør på halvdelen af 11-0 med 1 af 2 stykker valgt | `scripts/screenshot_maskiner.py` | ok |

Fuld suite: 320 passed, 8 skipped.

![Maskiner, pc](screenshots/maskiner-desktop.png)
![Såsæd, pc](screenshots/saasaed-desktop.png)
![Såning med såsæd i frø pr. m², mobil](screenshots/plan-saaning-froe-mobil.png)
![Jordbearbejdning med maskine, mobil](screenshots/plan-maskine-mobil.png)
![Udfør på en del: det planlagte stykke er valgt, pc](screenshots/plan-udfoer-del-desktop.png)

---

## Andre midler: kalk, kompost, jordforbedring (2026-12-04)

PO: "en andre midler-side på samme måde, til kalk etc., hvor man bare indtaster en koncentration, vægt, beskrivelse".

- **Side `/midler`** (menuen "Andre midler"): navn, art (kalk eller andet middel), enhed (kg, t, liter, m³, stk.), koncentration
  i % af noget (CaCO₃, Ca, Mg, tørstof …), vægt pr. enhed (til liter, m³ og stk., fx en bigbag på 600 kg) og beskrivelse.
  Lager som for gødning og såsæd. Kalk oprettes ikke længere på Gødning-siden.
- **Plan:** "Kalk og andre midler" viser midlerne med lager; mængden pr. ha eller i alt, og vist som kg af stoffet pr. ha
  (2 t/ha kalkstensmel med 80 % CaCO₃ = 1.600 kg CaCO₃ pr. ha; 2 m³ kompost à 650 kg med 60 % tørstof = 780 kg tørstof pr. ha).
- **Fejl fundet og rettet:** "Fjern" på en type med lagerposter gav en databasefejl (også på Gødning og Såsæd); nu arkiveres den.
- Migration 0015: `input.koncentration_pct`, `koncentration_af`, `vaegt_kg_pr_enhed`, `beskrivelse`.

| Hvad | Test | Resultat |
|---|---|---|
| Koncentration, vægt pr. enhed og beskrivelse; koncentration kræver "af hvad"; grænser og dubletter | `test_concentration_weight_and_description` | grøn |
| Kompost i alt 48 t på 4,8 ha = 10 t/ha i planen; lager, planlagt og efter plan | `test_lime_and_other_products_in_a_planned_pass_and_on_stock` | grøn |
| Siden: opret, fejl ved ugyldigt tal, lager, ikke på Gødning-siden, fjern (arkiveres når der er lagerposter) | `test_products_page` | grøn |
| Edge (mobil og pc): siden og planformularen, 2 t/ha → 1.600 kg CaCO₃ pr. ha | `scripts/screenshot_midler.py` | ok |

Fuld suite: 323 passed, 8 skipped.

![Andre midler, pc](screenshots/midler-desktop.png)
![Kalk i planen, mobil](screenshots/plan-kalk-mobil.png)

---

## Drift: planlagt arbejde udført med GPS-spor fra telefonen (2026-12-04)

PO: en separat fane til kørsel, hvor man igangsætter planlagt arbejde uden at "fedte i planlægningen"; en "easy" løsning med
telefonens grove GPS, og et dataformat der senere kan tage RTK, AgOpenGPS og sensorer (liftarme, PTO). Android-telefon.

- **Fanen `/drift`** (menuen "Drift"): planlagt arbejde som store kort med Start. Optagelsen bruger browserens GPS
  (`watchPosition`, høj nøjagtighed), Wake Lock (skærmen slukker ikke), og gemmer punkterne i telefonen (localStorage) til de
  er sendt. Punkterne sendes hvert 10. sekund i nummererede bidder (`POST /api/spor/{uuid}/punkter`), så et genforsøg efter
  netudfald ikke giver dobbelte punkter. Pause, Stop, Kør videre og Kassér. En genindlæst side fortsætter optagelsen.
- **Dækket areal:** sporet deles ved pauser over 60 s og spring over 60 m, punkter med nøjagtighed over 15 m udelades, og
  linjen bufres med den halve arbejdsbredde (flade ender), klippet til opgavens områder. Bredden kommer fra maskinen og kan rettes.
  Arbejdstid = tid i bevægelse ved 1–25 km/t.
- **Data (migration 0016):** `spor` (én optagelse), `spor_punkt` (tid, punkt, fart, retning, nøjagtighed, og tomme felter til
  RTK-fix, redskab nede, sektioner og PTO), `aktivitet_spor` (bredde, km, tider). Punkterne kan ikke ændres; koblingen er låst
  på udført arbejde. Kørslens flade får `flade_kilde = "spor"`; planen viser "GPS-spor, x km, y m bredde" og tegner linjen.

| Hvad | Test | Resultat |
|---|---|---|
| Punkter gemmes én gang, også sendt to gange; start/slut; linjen; afsluttet spor tager ikke flere; ulæselige punkter afvises; punkter kan ikke ændres | `test_points_are_stored_once_and_the_line_is_kept` | grøn |
| 600 m × 10 m = 0,6 ha med flade ender; unøjagtige punkter udelades; en pause deler sporet | `test_coverage_is_the_line_buffered_with_the_width` | grøn |
| Drift-siden viser planlagt arbejde med maskinens bredde | `test_drift_page_lists_planned_work_with_the_machine_width` | grøn |
| Fire baner à 20 m over en mark på 80 × 600 m: 4,8 ha (2,4 ha med 10 m); gemt som udført med sporets flade, kobling, audit; sporet kan ikke kasseres bagefter; planen viser GPS-spor og linjen | `test_carry_out_planned_work_with_a_track` | grøn |
| Spor uden for opgavens områder afvises, opgaven forbliver planlagt, sporet kan kasseres | `test_a_track_elsewhere_is_refused_and_can_be_discarded` | grøn |
| Migration 0016 ned og op igen; `alembic check` | manuelt | ok |
| Edge, mobil: Drift-oversigten | `scripts/screenshot_drift.py` | ok |
| Edge: optagelse og færdig-visning (sporet afspilles i sidens egen GPS-funktion) | `scripts/screenshot_drift.py` | **ikke taget**: PC'en løb tør for hukommelse (Docker/WSL bruger ca. 13 GB, ingen sidefil) |
| I traktoren med Android | manuelt hos PO | afventer |

Fuld suite: 328 passed, 8 skipped. En testfejl undervejs: testdatabasen tømte ikke `maskine` mellem tests (rettet i conftest).

![Drift-oversigten, mobil](screenshots/drift-mobil.png)

### Opfølgning: kørselsvisning som et navigationskort (2026-12-04)

PO: "en Google Maps-agtig UI med hastighed, kørselsspor, map view". Optagelsen er nu et kort i fuld skærm: en pil for position
og retning, sporet tegnet som et bånd i redskabets bredde (bredden i pixels følger zoom), et GPS-mærke (grøn ≤ 5 m, gul ≤ 15 m,
rød "svag GPS"), en knap der centrerer igen, og et panel med stor hastighed, tid, km og ca. ha (km × bredde, overlap tæller med;
det præcise areal beregnes ved Stop). Sporet deles ved pauser og spring som på serveren.

| Hvad | Test | Resultat |
|---|---|---|
| `drift.js` i Node med stand-ins for Leaflet og browseren: 100 s kørsel, 2 min pause, 50 s kørsel → to baner (101 og 51 punkter), 300 m, bånd 36 px for 12 m ved zoom 18 på 56° N, ca. 0,36 ha, 152 punkter sendt i én bid | scratch-script (ingen browser, PC'ens hukommelse) | ok |
| Serverens tests for Drift og planen | `tests/test_drift.py`, `tests/test_plan_sider.py` | grøn |
| På en Android-telefon i traktoren | manuelt hos PO | afventer |

### Opfølgning: Drift uden net (2026-12-04)

PO: Drift skal virke uden forbindelse til serveren (telefonen er kun på gårdens wifi, Tailscale kommer senere).

- **Service workeren** gemmer `/drift` (netværk først, kopien bruges kun uden net; aldrig en omdirigering til login), dens filer
  (drift.js, app.js, Leaflet) og viste luftfoto-fliser (højst 3.000). Det er en bevidst undtagelse fra "sider med gårdens data
  gemmes ikke": kopien slettes, når login-siden vises (efter log ud). Optagelser, der ikke er sendt, ligger i localStorage og røres ikke.
- **Opgavernes omrids** står i siden (`data-opgaver`), så kortet tegner dem uden net.
- **Stop uden net:** kørslen lægges i "Kørsler på telefonen", telefonen er fri til næste opgave (Start står som "På telefonen"
  for opgaver med en kørsel på telefonen). Køen sendes ved `online`, hvert 30. sekund og ved sidevisning; derefter Afslut.
  Et svar tæller først som sendt, når serveren svarer med sporets id (en udløbet session giver 401, og punkterne bliver liggende).
- Uden net vises det; beregning, gem og kassér siger "Ingen forbindelse" i stedet for at fejle.

| Hvad | Test | Resultat |
|---|---|---|
| Siden har opgavernes omrids og køens felter; service workeren gemmer Drift (ikke omdirigeringer) og dens filer; app.js sletter kopien på login-siden | `test_drift_page_works_offline` | grøn |
| `drift.js` i Node: optagelse som før; derefter Stop uden net → køen har 183 punkter (152 sendt), telefonen er fri, Start spærret for opgaven, køen gemt i localStorage; net igen → alle 183 sendt, kortet "Afslut" vises | `test_drift_js.py` (Node, ingen browser) | grøn |
| På en Android-telefon uden net i marken | manuelt hos PO | afventer |

Fuld suite: 330 passed, 8 skipped.

### Opfølgning: maskinen giver bredden i Drift (2026-12-04)

PO: når man spreder gødning (og ved anden kørsel), har maskinen en fast bredde; den skal kobles på i Drift og bruges i stedet
for at blive tastet. Forskellige spredebredder håndteres senere.

- Planens formularer havde allerede maskinvalg for alle kørselstyper (gødning: gødningsspreder og gyllevogn; kalk: spreder).
- Drift: hvert opgavekort har en maskinvælger med maskiner til arbejdet (alle maskiner for arbejde uden liste), den planlagte valgt.
  Bredden kommer fra maskinen og er låst i Færdig-visningen ("fra Harve 20 m"); har maskinen ingen bredde, tastes den.
  Den valgte maskine sendes med og gemmes på den udførte kørsel (`redskab_id`), også når det er en anden end den planlagte.

| Hvad | Test | Resultat |
|---|---|---|
| Kortet viser maskiner til arbejdet med den planlagte valgt; en anden maskine valgt i marken giver dens bredde (10 m → 2,4 ha) og gemmes på kørslen | `test_the_machine_chosen_in_the_field_gives_the_width` | grøn |
| `drift.js`: maskinen fra kortet bliver optagelsens maskine og bredde (knappen har ingen bredde) | `test_drift_js.py` | grøn |

Fuld suite: 331 passed, 8 skipped.

---

## F1 Flere bedrifter: databasen holder bedrifterne adskilt (2026-12-04)

PO: systemet skal kunne have flere bedrifter (licenser), og hver må kun se sit eget.

- **Migration 0017:** rollen `markregister_app` (ikke superbruger, så Row-Level Security gælder), `aktuel_bedrift()`,
  `bruger_bedrift` (ejer/medarbejder/konsulent), `bedrift_id` på kørsler, inputs, maskiner, spor, lagerposter og
  importer (standard: den aktive bedrift), regler på alle tabeller med gårdens data (børnetabeller via forælderen),
  bedrift i auditloggen og på login-sessionen, og id'er fra telefonen unikke pr. bedrift. Udførte kørsler kan ikke
  flyttes til en anden bedrift (triggeren).
- **App:** webappens forbindelser kører som app-rollen (`MARKREGISTER_DB_APP_ROLE`); login-tjekket vælger bedriften og
  sætter den for hver transaktion. Migrationer og kommandolinjen kører som ejer og ser alt. Indtil F3 kobles en bruger
  uden tilknytning på, når installationen har højst én bedrift; med flere bedrifter afvises den.
- **Gendannelse** opretter rollen, før dumpet indlæses (ellers stopper `pg_restore` på en ny server).

| Hvad | Test | Resultat |
|---|---|---|
| Hver bedrift ser kun sine egne data på plan, maskiner, gødning, Drift og kortets områder | `test_each_farm_sees_only_its_own_data` | grøn |
| Den anden bedrifts opgave, område, maskine og spor: 404/422; samme spor-id giver et eget spor, den andens er urørt | `test_another_farms_ids_are_not_found` | grøn |
| Som app-rollen med kun den aktive bedrift sat: 11 tabeller viser kun egne rækker, og en ny række lander i den aktive bedrift | `test_the_database_keeps_farms_apart_without_the_app` | grøn |
| Skift af bedrift i menuen, konsulent kan kun læse, skift til fremmed bedrift afvises, auditloggen har bedriften | `test_switching_farm_and_a_read_only_consultant` | grøn |
| Flere bedrifter: bruger uden tilknytning får 403; én bedrift: brugeren kobles på som før | `test_with_several_farms_…`, `test_a_single_farm_installation_works_as_before` | grøn |
| Alle eksisterende tests med appen som app-rollen (RLS slået til) | hele suiten | 337 passed |
| Backup-rundtur på en frisk server | `test_backup.py` (Docker) | ikke kørt (hukommelse) |

Fundet undervejs: id'er fra telefonen var unikke på tværs af bedrifter. Under RLS ville samme id hos en anden bedrift give
en databasefejl (og røbe, at id'et fandtes); de er nu unikke pr. bedrift. Bedriftstabellen viser de bedrifter, brugeren
hører til, så skiftet virker.

---

## M11 U2, U3, U5 og V4 Jordprøver (2026-12-05, nat)

- **U2:** `/` og login sender til Marker (`/bedrift`); menusiden er slettet. Test: `test_the_front_page_is_the_fields`.
- **U3:** Kort-fanen er væk; tegn, ret grænse, del og flet er "Tegn og ret marker" (`/bedrift/tegn`) under Marker; `/kort` sender
  videre. Kortets tests kører mod den nye adresse. Test: `test_the_kort_tab_is_gone_and_its_tools_live_under_marker`.
- **U5:** markår vælges i topbjælken og huskes (cookie `__Host-markaar`); 9 sidevælgere fjernet; `?aar=` vinder.
  Test: `test_the_year_is_chosen_once_in_the_menu` (også at en udefrakommende `tilbage`-adresse afvises).
- **V4 Jordprøver:** se tasks.md. Tests: `test_the_labs_file_in_two_formats`, `test_samples_land_on_their_field_and_are_summed_up`,
  `test_the_soil_sample_page`.

Fuld suite: 343 passed, 8 skipped. Screenshots er ikke taget i nat (PC'ens hukommelse).

## P8 Behov (2026-12-05)

- `/plan/behov?saeson=` (og `?aar=`) summerer sæsonens planlagte mængder pr. input med lager og mangel, og udsæd pr. afgrøde
  og sort i kg, med 0 decimaler. Knap fra Plan. Tests: `test_planned_amounts_stock_and_seed` (to felter i én kørsel, udført
  arbejde trukket fra lager men ikke med i behov, slettet kørsel ikke talt, sort med mellemrum samlet, såning uden kg/ha talt
  for sig), `test_no_planned_work_says_so`.
- Browsertjek på demo-databasen uden JS-fejl. Screenshots: `docs/screenshots/p8-behov-mobil.png`, `p8-behov-desktop.png`.

Fuld suite: 445 passed, 8 skipped.

## V25 Antagelser: screenshots og mobil-layout (2026-12-05)

- Siden gennemgået som demo-bruger i 390 px og 1280 px bredde: ingen vandret overflow, ingen JS-fejl.
- CSS: `.form > * { min-width: 0 }` og stablet `table.antagelser` under 640 px.
- Fuld testkørsel: 441 bestået, 8 sprunget over, 1 ustabil (`test_auth::test_the_front_page_is_i_dag`, består alene).

![mobil](screenshots/v25-antagelser-mobil.png) ![desktop](screenshots/v25-antagelser-desktop.png)

## Rundtur i GUI'en: brugbarhed på telefon og PC (2026-12-05)

- Alle hovedsider (I dag, Marker, Plan, Drift, Lager, Maskiner, Notater, Priser, Tilskud, Markside, Fællesskema, Viden m.fl.)
  åbnet som demo-bruger i 390 px og 1280 px bredde med Playwright: ingen vandret overflow, ingen JS-fejl.
- Rettet: Plans værktøjslinje brydes over flere linjer; bedriftssidens links i fire grupper; `table.stack` (rækker som kort på
  telefon) på Lager (beholdning og lagerposter), Tilskud og Markside (Kørsler, Historik); ens knapper på I dag.
- Fuld testkørsel: 445 bestået, 8 sprunget over. ruff grøn.
- Manglende screenshots taget: D7 notater, O1 markside (4 faner), O4 fællesskema, V8 tilskud, V17 priser, U1 lager.

![I dag mobil](screenshots/u-gui-idag-mobil.png) ![Marker mobil](screenshots/u-gui-bedrift-mobil.png)
![Marker desktop](screenshots/u-gui-bedrift-desktop.png) ![Plan mobil](screenshots/u-gui-plan-mobil.png)
![Lager mobil](screenshots/u-gui-lager-mobil.png) ![Tilskud mobil](screenshots/u-gui-tilskud-mobil.png)
![Markside kørsler mobil](screenshots/o1-markside-koersler-mobil.png) ![Markside historik mobil](screenshots/o1-markside-historik-mobil.png)
![Notater mobil](screenshots/d7-notater-mobil.png) ![Priser mobil](screenshots/v17-priser-mobil.png)
![Fællesskema mobil](screenshots/o4-faellesskema-mobil.png)

## P7 Sædskiftematrix (2026-12-06)

- Tests: `test_matrix_takes_the_most_overlapping_area_then_markdata`, `test_matrix_page` og link fra Plan i `test_notater.py`.
- Browsertjek på demo-databasen i 390 px og 1280 px: ingen vandret overflow (matricen ruller i sig selv på telefon), ingen JS-fejl.
- Fuld testkørsel: 447 bestået, 8 sprunget over.

![mobil](screenshots/p7-saedskifte-mobil.png) ![desktop](screenshots/p7-saedskifte-desktop.png)

## P4–P6 Sæsonplan, planlæg for flere områder, kopiér plan (2026-12-06)

- Tests i `tests/test_saesonplan.py`: tabel, koder, kørsler og totaler; rækkeafstand bevares ved samme afgrøde; samme uge og
  ugedag et år frem (også uge 53); kopi i sæsonen med samme dosis og omregnet mængde; kopi fra sidste sæson; afviste kopier.
- Browsertjek på demo-databasen i 390 px og 1280 px: afgrøde og sort rettet og bevaret efter genindlæsning, totaler opdateret,
  to områder valgt og en kørsel planlagt på begge (P5, kun tjekket i browser), en kørsel kopieret fra 3a til 3b.
  Ingen vandret overflow, ingen JS-fejl.
- Fuld testkørsel: 455 bestået, 8 sprunget over. `alembic check`: ingen ændringer.

![Sæsonplan mobil](screenshots/p4-saesonplan-mobil.png) ![Sæsonplan desktop](screenshots/p4-saesonplan-desktop.png)
![Planlæg mobil](screenshots/p5-planlaeg-mobil.png) ![Planlæg desktop](screenshots/p5-planlaeg-desktop.png)
![Kopiér mobil](screenshots/p6-kopier-mobil.png) ![Kopiér desktop](screenshots/p6-kopier-desktop.png)

## U6 Søgbare lister (2026-12-06)

- Tests: `tests/test_soegeliste.py` (17): søgning på navn og kode, valg med mus, taster og finger (i browser), anden tekst
  beholder valget, almindelig liste uden scriptet, alle lange lister er søgbare, varer i brug står øverst.
- Browsertjek på demo-databasen i 390 px og 1280 px: "byg" finder al byg med den brugte øverst; kode og Enter gemmer i
  Sæsonplan og holder efter genindlæsning; Escape lukker listen, ikke dialogen; såsæden "laur" udfylder afgrøde og sort.
  Ingen vandret overflow, ingen JS-fejl. Listerne på scenariets egen side og på marksiden er kun tjekket med test, ikke i browser.
- Knappen "Ny såsæd", når intet findes ved såning, kom med U7 (nedenfor).
- Fuld testkørsel: 472 bestået, 8 sprunget over. `alembic check`: ingen ændringer.

![Sæsonplan mobil](screenshots/u6-saesonplan-mobil.png) ![Sæsonplan desktop](screenshots/u6-saesonplan-desktop.png)
![Lager mobil](screenshots/u6-lager-saasaed-mobil.png) ![Lager desktop](screenshots/u6-lager-saasaed-desktop.png)
![Såning mobil](screenshots/u6-saaning-i-brug-mobil.png) ![Såning desktop](screenshots/u6-saaning-i-brug-desktop.png)

## U7 Såning ud fra såsæd (2026-12-06)

- Tests: `tests/test_saaning_saasaed.py` (15): koden er påkrævet, flere koder med én standard, en kode såsæden ikke har afvises,
  efterafgrøde lader hovedafgrøden stå, ny såsæd fra såformularen uden lager, egen såsæd øverst i Plan og Sæsonplan.
- Browsertjek på demo-databasen i 390 px og 1280 px: intet fund viser "Ny såsæd", og den nye såsæd (0 kg på lager) er valgt med
  kode og sort; såsæd med to koder tilbyder kun de to; såning af olieræddike ændrer ikke hovedafgrøden.
  Ingen vandret overflow, ingen JS-fejl.
- Begrænsning: kravet om såsæd ligger i formularen. Serveren tager stadig imod en såning uden (spørgsmål i `status-nat.md`).
- Har området ingen hovedafgrøde, står en sået efterafgrøde kun som kørsel; feltet Efterafgrøde i Sæsonplan udfyldes ikke.
- Migration 0035: to nye kolonner på `input`; eksisterende såsæd får ingen ekstra koder og er ikke efterafgrøde.
- Fuld testkørsel: 487 bestået, 8 sprunget over. `alembic check`: ingen ændringer. Derefter fik knappen "Ny såsæd" samme stil
  som de andre knapper; de 32 tests for søgelister og såning er kørt igen og bestået.

![Ingen fundet mobil](screenshots/u7-ingen-fundet-mobil.png) ![Ingen fundet desktop](screenshots/u7-ingen-fundet-desktop.png)
![Ny såsæd mobil](screenshots/u7-ny-saasaed-mobil.png) ![Ny såsæd desktop](screenshots/u7-ny-saasaed-desktop.png)
![Koder mobil](screenshots/u7-koder-mobil.png) ![Koder desktop](screenshots/u7-koder-desktop.png)
![Efterafgrøde mobil](screenshots/u7-efterafgroede-mobil.png) ![Efterafgrøde desktop](screenshots/u7-efterafgroede-desktop.png)
![Sæsonplan mobil](screenshots/u7-saesonplan-egen-mobil.png) ![Sæsonplan desktop](screenshots/u7-saesonplan-egen-desktop.png)
![Lager mobil](screenshots/u7-lager-saasaed-mobil.png) ![Lager desktop](screenshots/u7-lager-saasaed-desktop.png)

## S1 Standardmaskiner (2026-12-07)

- Tests: `tests/test_standardmaskiner.py` (5): kun de valgte oprettes, ingen kan tilføjes to gange, og de kan rettes bagefter.
- Browsertjek på demo-databasen: de seks forvalgte maskiner blev tilføjet fra dialogen.
- Bredder og hastigheder, der er mærket "antaget", er skøn. Migration 0036 tilføjer en slags maskine og en kolonne.

![Standardmaskiner mobil](screenshots/s1-standardmaskiner-mobil.png) ![Standardmaskiner desktop](screenshots/s1-standardmaskiner-desktop.png)
![Maskiner mobil](screenshots/s1-maskiner-mobil.png) ![Maskiner desktop](screenshots/s1-maskiner-desktop.png)

## S2 Skabeloner for en afgrøde (2026-12-07)

- Tests: `tests/test_skabeloner.py`: opret, ret, kopiér og slet; trin vises før noget gemmes; vare og dosis er påkrævet; advarsel
  ved samme arbejde eller overstået periode; alt eller intet gemmes; økologiske standarder har ingen sprøjtning.
- Browsertjek på demo-databasen: vinterhvede (konventionel) på 3a og vårbyg (økologisk) på 3b og 4 gav 4 og 16 planlagte kørsler.
  Efterårets trin for vinterhvede var slået fra med "Perioden er overstået".
- Fem ældre testfiler, der såede uden såsæd, er tilpasset efter aftale med PO; ingen forventninger er ændret.
- Planlagt vanding tæller ikke i vandregnskabet, før den er registreret på vandingssiden.

![Skabeloner mobil](screenshots/s2-skabeloner-mobil.png) ![Skabeloner desktop](screenshots/s2-skabeloner-desktop.png)
![Ny skabelon mobil](screenshots/s2-ny-skabelon-mobil.png) ![Ny skabelon desktop](screenshots/s2-ny-skabelon-desktop.png)
![Brug skabelon mobil](screenshots/s2-brug-skabelon-mobil.png) ![Brug skabelon desktop](screenshots/s2-brug-skabelon-desktop.png)
![Sæsonplan mobil](screenshots/s2-saesonplan-mobil.png) ![Sæsonplan desktop](screenshots/s2-saesonplan-desktop.png)

## S3 Svømmebaner på årshjulet (2026-12-07)

- Tests: `tests/test_svoemmebaner.py` og `tests/test_aarshjul.py`: placering, baner ved overlap, bånd fra såning til høst, timer pr.
  maskine, tomme tilstande, og i browseren på mobil og pc: tryk viser kørslen, navnene bliver stående, kun banerne ruller.
- Browsertjek på demo-databasen i 390 px og 1280 px: ingen vandret overflow, og et mærke åbner kørslen i Plan.
- Mangler såning eller høst, er båndet stiplet og mærket "skøn". Timer er areal delt med maskinens kapacitet, eller GPS-sporets tid.
- Farverne er kontrolleret for farveblindhed; bogstavet viser arbejdet, og ✓ med fyld viser udført.
- Fuld testkørsel for S1–S3: 529 bestået, 8 sprunget over. `alembic check`: ingen ændringer. Derefter er kun stil og
  afstand rettet (afkrydsningsfelter, månedsstreger, "Senest"), og de berørte tests er kørt igen.

![Årshjul uden arbejde mobil](screenshots/s3-aarshjul-tomt-mobil.png) ![Årshjul uden arbejde desktop](screenshots/s3-aarshjul-tomt-desktop.png)
![Årshjul marker mobil](screenshots/s3-aarshjul-marker-mobil.png) ![Årshjul marker desktop](screenshots/s3-aarshjul-marker-desktop.png)
![Årshjul maskiner mobil](screenshots/s3-aarshjul-maskiner-mobil.png) ![Årshjul maskiner desktop](screenshots/s3-aarshjul-maskiner-desktop.png)

## U8 Enklere menu (2026-12-07)

- Tests: `tests/test_menu.py` (10): grupper og faner, hver side i appen har en plads i menuen, hver fane åbner og er markeret,
  sæsonen følger med, kun ejeren ser Brugere, og på mobil rulles den åbne fane frem.
- Browsertjek på demo-databasen: alle faner åbnet i 390, 920 og 1280 px uden vandret overflow eller JS-fejl.
- Såsæd, gødning og midler er fortsat én side og derfor én fane. `/inputs` (bl.a. sprøjtemidler) har fået fanen Varekatalog.
- Rettet undervejs: Udskrift var bredere end skærmen på mobil, og Udskrift og marksiden viste kun første dag af en periode.
- Knapperne "Planlæg" og "Rediger markår" er beholdt på Marker. Syv ældre tests krævede links på Marker, som nu er faner i andre
  grupper; med PO's ja (2026-12-07) leder de efter linket i den rigtige gruppe.
- Fuld testkørsel: 540 bestået, 8 sprunget over. Ruff og `alembic check` uden fejl.

![Menu mobil](screenshots/u8-menu-mobil.png)
![Marker mobil](screenshots/u8-bedrift-mobil.png) ![Marker desktop](screenshots/u8-bedrift-desktop.png)
![Plan mobil](screenshots/u8-plan-mobil.png) ![Plan desktop](screenshots/u8-plan-desktop.png)
![Drift mobil](screenshots/u8-drift-mobil.png) ![Drift desktop](screenshots/u8-drift-desktop.png)
![Lager mobil](screenshots/u8-lager-mobil.png) ![Lager desktop](screenshots/u8-lager-desktop.png)
![Økonomi mobil](screenshots/u8-overblik-mobil.png) ![Økonomi desktop](screenshots/u8-overblik-desktop.png)
![Bruger mobil](screenshots/u8-sessioner-mobil.png) ![Bruger desktop](screenshots/u8-sessioner-desktop.png)
![Udskrift mobil](screenshots/u8-bedrift-udskrift-mobil.png) ![Udskrift desktop](screenshots/u8-bedrift-udskrift-desktop.png)

## D9 Kamera til notater (2026-12-08)

- Tests: `tests/test_kamera.py` (13): billeder, mærke, sted og dato; højst fem billeder; sendt to gange er ét notat; afvisninger;
  rettelse bagefter; adskilt pr. bedrift. Seks af dem kører i Edge mod en kørende server med den rigtige service worker: fem billeder
  og "Færdig", uden net og sendt senere, et billede ingen skrev på, kassér, en anden brugers billeder og en fil, der ikke er et billede.
- Migration 0038 prøvet begge veje på demo-databasen: et gammelt notats foto følger med, et uden foto er uændret.
- Fuld testkørsel: 553 bestået, 8 sprunget over. Ruff og `alembic check` uden fejl. Ingen vandret overflow i 390 og 1280 px.
- Ikke prøvet: en rigtig Android-telefon (kameraet, GPS og genvejen på app-ikonet). Billederne på skærmbillederne er tegnede.

![I dag mobil](screenshots/d9-idag-mobil.png) ![Kamera mobil](screenshots/d9-kamera-mobil.png)
![Kladde mobil](screenshots/d9-kladde-mobil.png) ![Uden net mobil](screenshots/d9-uden-net-mobil.png)
![Notater mobil](screenshots/d9-notater-mobil.png) ![Notater desktop](screenshots/d9-notater-desktop.png)
![I dag desktop](screenshots/d9-idag-desktop.png)

## V7 Satellit pr. mark (2026-12-09)

- Tests: `tests/test_satellit.py` (26) med en falsk Copernicus (intet net): klynger inden for 5 km, fast 10 m-gitter, indeks og
  skyer pr. pixel (SCL), raster til PostGIS og tilbage, kantpixels og "for lille eller smal", fejl (401/403, 402/429, 500,
  timeout), manglende nøgler, hentning fra første dag og derefter kun det nye, ingen dubletter, ændret grænse, en klynge der
  fejler, kvote brugt op, punktets tidsserie, markens middel med dækning, sammenligning på samme pixels, radar som VH/VV i dB,
  tidligere år på grafen, knappen på Markdata, siden, punkter der gemmes, adskilt pr. bedrift. Én kører i Edge: klik på kortet,
  se grafen, blad mellem dage.
- Migration 0039 prøvet op, ned og op på demo-databasen; `alembic check` uden forskel.
- Fuld testkørsel: 576 bestået, 8 sprunget over (inden de to tests blev rettet efter aftale; derefter 26/26 i `test_satellit.py`).
  Kørt med `MARKREGISTER_DATAFORDELER_API_KEY=` tom: med nøglen henter browsertestene rigtige luftfoto-fliser, og
  `test_saaning_saasaed` gik i timeout, da Datafordeler var langsom. Ruff uden fejl. Ingen vandret overflow i 390 og 1280 px.
- Prøvekørsel mod Copernicus med rigtige nøgler og bedriftens ene mark i 2026 (8,8 ha, 880 pixels), maj 2026, uden at gemme:
  - Sentinel-2: 16 billeder på 119 s, 7 dage med skyfri pixels (10–100 % af marken). NDVI (median) 0,46 den 1/5 og 0,81 den
    28/5. Skyede dage havde SCL 9 og blev sorteret fra.
  - Sentinel-1: 19 dage på 190 s, VH/VV mellem −8,7 og −6,1 dB.
  - Forbrug: 4 credits pr. job (8 i alt) af 10.000 pr. måned. En hel sæson pr. job er ikke målt endnu.
- Skærmbillederne bruger tegnede data på testmarken, ikke bedriftens.

![Satellit desktop](screenshots/v7-satellit-desktop.png) ![Satellit mobil](screenshots/v7-satellit-mobil.png)
![Markdata desktop](screenshots/v7-markdata-desktop.png) ![Markdata mobil](screenshots/v7-markdata-mobil.png)
- Deployet 2026-12-09 efter backup `markregister-20261209-161825` (migration 0038 → 0039). Første build manglede `libexpat`
  til `rasterio`; rettet i Dockerfilen og fanget af en ny containertest (`test_container_can_read_satellite_rasters`).
- Hver kørsel henter de sidste 3 dage igen (PO 2026-12-09); tre tests ændret til det, og de fejlede mod den gamle kode først.

## V7b Satellitbilleder som lag (2026-12-09)

- Tests: `tests/test_satellit_lag.py` (8 nye; fejlede først mod koden uden farver: ukendt lag, ingen `rgb`-rækker,
  404 for bedriftssiden, ingen `#satlag`). Ægte farve og falsk farve pr. dag med skyer gennemsigtige; fast skala, ens
  alle dage (rød over skalaen klippes); dage hentet før V7b hentes én gang mere i farve, derefter kun det nye;
  bedriftskortet har alle marker og dagene, hvor mindst én mark er set; siden, data og PNG; tom side henviser til
  hentning; i browseren: vælg lag, synlighed 40 % sætter billedets opacity, laget huskes ved næste dag; bedriftskortet
  blader.
- To af de nye tests regnede forkert og blev rettet før grøn: mark 3 står i sky på dag 2 (3 farvebilleder, ikke 4),
  og punktet "mellem markerne" lå i kanten af mark 2.
- Fejl fundet undervejs: `Grid.bounds_wgs84` regnede kun to hjørner; et bredt gitter (20 km) gav syd nord for nord.
  Nu alle fire hjørner.
- Migration 0040 op, ned, op på `markregister_demo`; `alembic check` uden ændringer.
- Fuld pakke: 587 bestået, 9 sprunget over, 1 fejl: `test_same_message_and_similar_time_for_unknown_user_and_wrong_password`
  (tidsforskel over 50 ms under belastning fra en hentning i produktion); består alene. Ruff ren.
- Skærmbilleder (falske satellitdata, derfor urealistiske farver): `screenshots/v7b-mark-rgb-{desktop,mobil}.png`,
  `screenshots/v7b-bedrift-{desktop,mobil}.png`. Ingen vandret scroll på mobil.

## Jordprøver: knapper, pop-op og lag på kortet (feedback 2026-12-09)

- Tests: `tests/test_jordproever_kort.py` (5 nye; fejlede først). "Indlæs fil" og "Tast en prøve" er knapper, der åbner
  hver sin dialog; siden har intet kort; en fejl i fil eller prøve åbner sin dialog igen med fejlen; oversigtskortet har
  laget "Jordprøver", slukket fra start, tændt viser alle prøvepunkter (farvet efter Rt), og det slukkes igen.
- OSM-beskeden: appens `Referrer-Policy: same-origin` sendte ingen Referer til tile.openstreetmap.org, som OSM's regler
  kræver. Jordprøvekortet og satellitkortet manglede `referrerPolicy` på kortlaget (de andre kort havde det). En test
  tjekker nu alle `L.tileLayer`-kald. Kun appens adresse (origin) sendes, ingen sti.
- Prøvenummeret i værktøjstippet sættes som tekst, ikke HTML (det kommer fra laboratoriets fil).
- Skærmbilleder: `screenshots/jordproever-{knapper,tast,lag}-{desktop,mobil}.png`. Ingen vandret scroll på mobil.

## U9a del 1: Farv efter på oversigtskortet (2026-12-09)

- Tests: `tests/test_kortfarver.py`. Fejlede først (modulet fandtes ikke). Hvid til blå på fast skala; kvælstof
  (0–250 kg N/ha), retention (0–100 %), JB (1–12) med værdi som tekst; vandingsbehov er Vanding-sidens underskud;
  forfrugt i afgrødegruppens farve; status i sæsonen (planlagt, forsinket, sået, gødet, høstet) med hver sin farve;
  ukendt valg afvises (422); siden har valget. Browsertesten (vælg Kvælstof, valget huskes, tilbage til afgrøde) blev
  skrevet efter koden og har ikke vist rødt.
- Marker uden værdi er grå med skravering og "ingen data" i forklaringen.
- Skærmbilleder: `screenshots/u9a-farv-efter-{desktop,mobil}.png`. Ingen vandret scroll på mobil.

## U9a del 2: lag til og fra på oversigtskortet (2026-12-09)

- Tests: `tests/test_kortlag.py` (10; de 9 første fejlede først, fordi modulet ikke fandtes). Retention og
  udledningsgrænser fra SGAV hvid til blå med værdi som tekst, "ingen data" uden værdi, fejl hos SGAV giver 502 med
  "kunne ikke hentes", intet hentes uden marker; skyggekortets felt spørger Datafordeler om det rigtige område i
  EPSG:3857 og nøglen når aldrig siden; årets kørte spor; live position (kun uafsluttede optagelser, nyeste punkt, grå
  efter 2 min, glemt efter 12 t); browsertest slår retention og live position til og fra.
- En testfejl undervejs: live-testen hang, fordi `user`-fixturen skriver i en anden forbindelse end testens
  transaktion; brugeren oprettes nu i testens egen session.
- Bluespots er ikke bygget (ingen kilde fundet hos Datafordeler); se `tasks.md`.
- Skærmbilleder: `screenshots/u9a-lag-{desktop,mobil}.png` (taget før retentionslaget blev lagt under markerne).

## U9a: lavninger (bluespots) beregnet fra højdemodellen (2026-12-09)

- Tests i `tests/test_kortlag.py`: en hældende flade med en 0,8 m dyb grube giver farve i gruben og intet på skrånin-
  gen; beregnes én gang og huskes; ingen marker, intet billede; siden har laget med nøglen, data og PNG serveres, fejl
  i højdemodellen giver 502. De tre første fejlede først; browsertesten (slå til og fra) blev skrevet efter koden.
- Prøve mod produktionens marker og den rigtige højdemodel (kun læsning): område 2,4 × 2,9 km, 3,5 s, PNG 137 kB.

## D10: Hvilken plante er det? (Pl@ntNet, 2026-12-09)

- Tests: `tests/test_plantnet.py` (9, alle fejlede først, fordi modulet ikke fandtes). Højst 5 fotos sendes, uden
  EXIF, med `lang=da` og organ "auto"; de 3 bedste bud med dansk navn, latinsk navn og procent; ingen art fundet,
  kvoten brugt, nede, timeout og afvist nøgle giver hver sin besked uden nøglen; notat uden fotos sendes ikke; bud
  gemmes, "Spørg igen" erstatter dem, en fejl beholder de gamle, buddene slettes med notatet; knappen vises kun med
  nøglen, og nøglen er aldrig i siden.
- Migration 0041 op, ned og op på `markregister_demo`; `alembic check` uden ændringer.
- Skærmbilleder: `screenshots/d10-plante-{desktop,mobil}.png` (falsk Pl@ntNet-svar).

## Automatisk backup (2026-12-09)

- PO godkendte automatisk backup 2026-12-09. `scripts/auto_backup.ps1` kørt to gange i hånden: kode 0,
  `C:\Users\willi\markregister-backups\markregister-20261209-215802` med schema 0040 og 580 satellitbilleder i manifestet.
  Loggen `backup.log` er UTF-8 og læsbar.
- `scripts/planlaeg_backup.ps1` har registreret opgaven "markregister backup" for brugeren (uden administrator):
  tilstand Ready, næste kørsel 10-12-2026 02:43. De ældre backups fra `backups/` er kopieret til samme mappe (32 i alt).
- Ikke testet: at opgaven faktisk kører om natten. Tjek `backup.log` i morgen.
- Rigtigt opslag efter deploy (2026-12-09): først 403 "remote IP not allowed"; efter PO tillod serverens IP på
  my.plantnet.org svarede Pl@ntNet 200 med 3 bud (tegnet testbillede, 0 % sikkerhed) og 499 opslag tilbage.

## P10 del 1–3: data, kvælstofkurver, skabeloner (2026-12-10, natten)

- **Del 1, data (migration 0042):** `tests/test_afgroedeprofiler.py` (11 tests) dækker:
  - de 25 profiler og deres koder, kurvens form og optimum;
  - at flerårige er låst, og at en låst mark kun får sin egen afgrøde som kandidat;
  - antaget pris efter dyrkningsform og antaget udbytte fra kurven;
  - maskinens kapacitet, diesel og maskinstation (`hours_and_costs`);
  - siderne Bedrift (dyrkningsform: økologisk og konventionel sammen afvises med 422), Maskiner (de tre nye felter, * = foreslået) og Markplan (låsen gemmes).
- **Del 2, kvælstofkurver (migration 0043):** `tests/test_kvaelstofkurver.py` (7 tests) dækker:
  - at hver model finder sin egen kurve igen fra punkterne (R² > 0,999);
  - at en ren parabel giver et højere optimum end plateau-modellen på data, der flader ud;
  - fejl i punkter med linjenummer;
  - at bedriftens kurve erstatter den antagne for alle afgrødens koder, indtil den nulstilles;
  - siden (graf, R², gem, nulstil, 422 ved for få punkter).
  
  Tabellen `kvaelstofkurve` er adskilt pr. bedrift (row-level security, med i `OWN` i `test_faelles_data.py`).
- **Del 3, skabeloner (migration 0044):** `tests/test_skabeloner_p10.py` (5 tests) dækker:
  - en økologisk og en konventionel skabelon for hver af de 25 afgrøder;
  - ingen sprøjtning i økologiske skabeloner;
  - at hver jordbearbejdning har sin art;
  - at brak kun har ét slæt;
  - at to skabeloner er regenerative, og at bedriftens dyrkningsformer vælger skabelonerne;
  - at arten gemmes på kørslen og vises som "Pløjning" og "Harvning";
  - at vanding kun foreslås og planlægges, hvor marken kan vandes;
  - formularen med "Regenerativ" og "Slags jordbearbejdning".
  
  Slæt kan nu planlægges (`plan.PLAN_TYPES`).
- Ændrede eksisterende tests (krav ændret af P10):
  - `test_standards_for_four_crops_in_both_forms` kræver nu, at de fire første afgrøder stadig er der, ikke at der kun er fire.
  - Fem tests bruger fixturen `no_assumed_figures` (se `docs/status-nat.md`).
- Migrationerne 0042, 0043 og 0044 er kørt op, ned og op på en demo-database, og `alembic check` er ren.
- Skærmbilleder (mobil + desktop, `scripts/screenshot_p10.py` på demo-databasen): `p10-dyrkningsform`, `p10-maskiner`, `p10-markplan`,
  `p10-kvaelstofkurve-antaget`, `p10-kvaelstofkurve-tilpasset` (R² 0,996, optimum 173 kg N/ha) og `p10-skabeloner`.
- Hele testpakken: 645 bestået, 2 fejl. `test_idag` er rettet for det nye krav, og `test_svoemmebaner::test_in_the_browser[1280]` var flaky (bestod ved genkørsel).

## P10 del 4: planlægningsbordet (2026-12-10, natten)

- `tests/test_bord.py` (8 tests) dækker:
  - en ændring vises som + og − mod den gemte plan, pr. mark og i alt, og intet gemmes ved at se;
  - kg N flytter udbyttet langs kurven (0 giver mindre, over plateauet giver det samme), og omkostningen følger N; kvælstofpanelet har graf, norm, optimum og valgt;
  - byt afgrøder mellem to marker (vanding bliver på marken);
  - beregnerens plan som enkelte ændringer, og ingen forslag, når de er taget;
  - timer, diesel, maskinstation og egne omkostninger hver for sig, timer pr. måned; en maskinstationspris erstatter timer og diesel;
  - "Gem i planen" skriver afgrøde, efterafgrøde og valgt kg N;
  - siden (felter, skyder, graf, byt uden at gemme, gem med 303);
  - i browseren (390 px, ingen vandret rulning): skyderen regner igen og markerer marken ændret, og byt virker uden at gemme.
- "Ingen løsning" giver en besked og ændrer intet (`NoSolution`, testet). Låste marker dækkes af `test_a_locked_field_keeps_its_crop_in_the_suggestion`; bordet bruger beregneren uændret.
- Migration 0045 (`mark_version.planlagt_n_kg_ha`) er kørt op, ned og op på en demo-database, og `alembic check` er ren.
- Skærmbilleder: `p10-bord` og `p10-bord-forslag` (mobil + desktop).

## P10 del 5: Plan-siden med de fem trin (2026-12-10, natten)

- `tests/test_proces.py` (5 tests) dækker:
  - de fem trin i rækkefølge, hver "klar" eller hvad der mangler (ingen marker, jordtype, ingen kørsler, trin 5 venter på trin 4);
  - at en ændring i trin 2 markerer de godkendte trin 2 og 3 "skal tjekkes igen", at trin 1 forbliver godkendt, og at intet slettes;
  - markplan fra skabelonerne: gødning med markens valgte 90 kg N/ha (dosis × N-indhold), ingen vanding på en mark, der ikke kan vandes, såning uden udsæd udeladt og nævnt, og ingen dobbelte kørsler ved anden kørsel;
  - vanding på en mark, der kan vandes;
  - siden (trinene, skabelonvalg pr. mark, link til bordet, godkend og lav med 303).
- Tabellen `plan_trin` er adskilt pr. bedrift (row-level security, med i `OWN`). Migration 0046 er kørt op, ned og op på en demo-database, og `alembic check` er ren.
- På demo-databasen lavede "Lav kørsler fra skabelonerne" 28 kørsler på 8 marker; anden gang 0.
- Skærmbilleder: `p10-trin` og `p10-trin-lavet` (mobil + desktop).

## P10: færre faner og loft pr. afgrøde (2026-12-10, PO: "det er fint det du foreslår")

- **Færre faner i Plan:** Oversigt, Kort, Planlægningsbord, Sæsonplan, Skabeloner og Behov. Markår og Tegn og ret hører
  under Oversigt (trin 1), Markplan, Kvælstof og Sædskifte under Planlægningsbord, Årshjul under Sæsonplan og Udskrift
  under Behov. Trinsiden linker til dem alle (linkene manglede før: Jinja springer `set` uden for en blok over; rettet).
- Ændrede eksisterende tests i `tests/test_menu.py` (kravet ændret af PO): fanelisten for Plan, hvor Markår-linket står
  (nu på trinsiden), hvilke fane siderne under hører til, og "uden markår" linker til `/bedrift/markaar/ny` fra trin 1.
- **Loft pr. afgrøde:** `tests/test_optimering_andel.py` (5 tests): tre ens marker får hver sin afgrøde ved 34 %; 100 %
  giver samme afgrøde overalt og 67 % to afgrøder; kan loftet ikke holdes, siger beregneren det; låste marker ændres
  ikke; bordets forslag viser beskeden. Antagelsen `MAX_CROP_SHARE_PCT` kan rettes under Antagelser.
- `scripts/auto_backup.ps1`: tre forsøg og fri plads i loggen; kørt i hånd med kode 0.
- Under fanerne står nu en linje "Mere:" med Plan-siderne uden egen fane (Markår, Tegn og ret, Markplan, Kvælstof,
  Sædskifte, Årshjul, Udskrift). Fem eksisterende tests (`test_aarshjul`, `test_kvaelstof`, `test_markplan`,
  `test_notater`, `test_saedskifte`) forventer et link til deres side fra Plan-kortet; de består uændret.
- Skærmbilleder: `p10-trin` og `p10-trin-lavet` (mobil + desktop) taget igen med de nye faner.

## P10: menuen ryddet op (2026-12-11, PO: "prøv det så kigger jeg på det")

- **Plan har fem faner:** Oversigt, Planlægningsbord, Kort, Sæsonplan, Behov. Linjen "Mere:" er fjernet igen.
  Markår og Tegn og ret nås fra trin 1, Kvælstof og Sædskifte fra trin 3, Skabeloner og Årshjul fra Sæsonplan
  ("Vis: Liste · Årshjul · Skabeloner"), Udskrift er en knap på Behov. Markplan (detaljer pr. mark) og gemte scenarier
  linkes fra bordet. **Økonomi → Scenarier** er fjernet som fane (bordet erstatter den). Ingen sider er slettet.
- **Kan vandes, vanding i mm og "Låst for forslag"** er flyttet til bordet (panelet under hver mark). De gælder med det
  samme for bordets tal og forslag og gemmes først med "Gem i planen"; mm uden for 0–500 afvises med 422.
- **En låst mark beholder hele sit valg** (også efterafgrøde og vanding) i beregnerens forslag, som briefen siger
  ("aldrig ændre"); før kunne beregneren foreslå en efterafgrøde på en låst mark.
- Nye tests i `tests/test_bord.py`: felterne på bordet (vises, gælder uden at gemme, gemmes, 422) og låsen i forslagene.
- Ændrede eksisterende tests (kravet ændret af PO): `test_menu.py` (fanelisten, Scenarier ikke i Økonomi, hvilken fane
  siderne under hører til) og fem tests, der fandt linket til deres side på Plan-kortet, finder det nu dér, hvor det
  linkes fra: `test_aarshjul` (Sæsonplan), `test_kvaelstof`, `test_saedskifte`, `test_notater` (trin 3) og
  `test_markplan` (bordet).

## P11: kort i siden og tabeller, der gemmes på stedet (2026-12-12)

Nye tests i `tests/test_sidelayout.py` (de fleste i Edge mod en rigtig server):

- Siden genindlæses ikke, og både siden og tabellen bliver, hvor de var, når Sæsonplan regner og gemmer, når en kørsel
  planlægges eller slettes, når en afgrøde ændres i Markplan, og når en almindelig formular sendes (Maskiner).
- Fejl (422) og manglende forbindelse vises nederst; det indtastede bliver stående.
- Valg på kortet markerer rækken og omvendt; afgrøde kan sættes på alle valgte marker.
- Kort til venstre og tabel til højre på pc, kort øverst på telefon; kortet kan foldes, og det huskes.
- Nøgletallene er synlige efter rulning på pc og telefon. Den aktive menu er tydelig.

Ændrede eksisterende tests (kravet ændret af PO): `test_menu` (grupper og faner), `test_bord`, `test_markplan` og
`test_bedrift_sider` (nye overskrifter), `test_behov` (fanen ligger i Drift), `test_aarshjul`, `test_saesonplan`,
`test_skabeloner` og `test_saaning_saasaed` (tabellen er på `/plan`), `test_soegeliste` (`saesonplan.html` er lagt ind i
`plan.html`, som stadig tjekkes).

Skærmbilleder: `docs/screenshots/p11-*` (`scripts/screenshot_p11.py`).

## P12: markgrænser, ny menu, Afgrødeplan pr. dyrkningsområde, hydranter (2026-12-13, PO: "ui er godkendt for nu")

Kørt: `uv run pytest` → **715 passed, 9 skipped**. `ruff check` og `ruff format --check` er rene. Deployet til
https://localhost og https://192.168.32.8 (begge `/health` ok); migrationerne 0047–0051 er kørt på den rigtige
database efter backup (`auto_backup.ps1`, kode 0).

Nye tests:

- `tests/test_hydranter.py`: opret, ret, flyt og slet; fejl ved manglende navn, for langt navn, uden punkt og uden for
  Danmark; laget på Kort og liste; gårdene holdes adskilt (`test_faelles_data`).
- `test_bord`: Afgrødeplan pr. dyrkningsområde (afgrøde, sort, efterafgrøde, kg N, lås), kg N i rækken, ingen
  "Byt afgrøder" og ingen "Regn igen", vanding pr. markgrænse og lås pr. område, i Edge.
- `test_proces`: hvad planen mangler (vist på Afgrødeplan og Driftsplan), og kørsler fra skabelonerne pr. område.
- `test_saaning_saasaed`: egen såsæd står øverst i Afgrødeplans afgrødeliste og udfylder afgrøde og sort.
- `test_sidelayout`: en afgrøde gemt på Afgrødeplan vises på Driftsplan.

Ændrede eksisterende tests (kravet ændret af PO): valg, scenarier, beregneren og låsen er nu pr. dyrkningsområde
(`test_bord`, `test_markplan`, `test_scenarier`, `test_optimering`, `test_optimering_andel`, `test_afgroedeprofiler`,
`test_antagelser`, `test_vanding`, `test_proces`). Ny menu og nye sidenavne (`test_menu`, `test_sidelayout`, `test_idag`,
`test_drift`, `test_behov`, `test_vanding`, `test_kort`, `test_markaar`, `test_bedrift_sider`, `test_plan_sider`,
`test_saesonplan`, `test_soegeliste`, `test_kvaelstof`, `test_notater`, `test_saedskifte`). Beskeder er toasts
(`#beskeder`). Fjernet, fordi funktionen er fjernet: testene af Oversigt-sidens fem trin og godkendelse, og
`test_crops_are_swapped_between_two_fields` ("Byt afgrøder").

Fundet ved skærmbilledet og rettet: kg N-feltet havde `step="5"`, så browseren nægtede at gemme, når en mængde ikke gik
op i 5; afgrødefeltet og kg N-feltet var for smalle.

Kendt: på pc ligger kolonnerne Udledning og Point uden for tabellens bredde; tabellen ruller vandret i sin boks.

Skærmbilleder (testdata): `docs/screenshots/p12-afgroedeplan-pc.png`, `-mobil.png`, `p12-hydranter-pc.png`, `-mobil.png`.

## P13: blandinger og efterafgrøder (13. december 2026)

- Nye tests: `tests/test_blandinger.py` (kg/ha, vægt og pris pr. komponent; kodeforslag 4/7/18/54/182 og ingen kode
  til efterafgrøder; manglende TKV; 9 afvisninger; oprettet som såsæd med dele; ret og fjern; listerne på Afgrødeplan;
  siden under Ressourcer med 422 og bevarede værdier) og `tests/test_efterafgroeder.py` (sidste sådato pr. art,
  høstvindue "kan ikke nås"/"kun ved tidlig høst", næste års vinterafgrøde før 20/10, blandingens tidligste dato,
  advarslen på Afgrødeplan uden at noget afvises). Skrevet først og set fejle (moduler manglede).
- Ændrede tests: `test_menu` (fanen Blandinger under Ressourcer), `test_faelles_data` (`blanding_del` ses gennem sin
  input; testen tjekker at den har row-level security).
- Hele pakken: **737 bestået, 9 sprunget over**. `ruff check` og `ruff format --check` rene.
- Deploy: backup 21:19 (kode 0), migration 0052 kørt, `/health` ok på https://localhost og https://192.168.32.8.
- Skærmbilleder (testdata): `screenshots/p13-blandinger-{pc,mobil}.png`, `screenshots/p13-afgroedeplan-{pc,mobil}.png`.
- Beslutninger og datoer til godkendelse: `docs/status-p13.md`.

## P14: blandinger som proxy og efterafgrøder i beregneren (13. december 2026)

- Nye tests, skrevet først og set fejle: `tests/test_blanding_lager.py` (intet eget lager, køb og optælling afvist,
  kan blandes af lageret, vægtet kg-pris, såning trækker komponenterne, Behov viser komponenterne, komponent uden TKV
  afvist, siden viser "kan blandes") og `tests/test_efterafgroede_effekt.py` (kg N/ha pr. jordtype, sen høst,
  mellemafgrøde før vintersæd, kan ikke nås, navnet i planen, pris af egen blanding, beregneren vælger efterafgrøde
  og bruger bedriftens egne, forslaget sætter navnet på Afgrødeplan).
- Ændrede tests (kravet ændret): `test_markplan` (28,0 i stedet for 28,1; forklaringen viser kg N/ha),
  `test_optimering` (77 kg i stedet for 83). I min egen nye test rettet forventede mængder til den nøjagtige
  vægtandel. Se `docs/status-p14.md`.
- Hele pakken: **751 bestået, 9 sprunget over**. `ruff check` og `ruff format --check` rene.
- Deploy: backup 22:26 (kode 0), migration 0053, `/health` ok på begge adresser.
- Under deployet blev Docker-containerne genstartet brat; PostgreSQL gendannede sig selv fra WAL ("automatic
  recovery"), data intakte (22 markgrænser, 66 kørsler). Portvideresendelsen til 443 og 5433 virkede ikke bagefter;
  løst ved at genskabe proxy-containeren og genstarte databasecontaineren (volumes urørte).
- Produktion, kun læst: beregneren tager 5 s og finder nu en plan under kvoten 1.347 kg (før P14: ingen, mindst
  1.384 kg), med efterafgrøde på alle 25 områder (17 × Olieræddike, 8 × Græs (udlæg)).
- I browser (Edge, testdata): "Tag" på et forslag sætter efterafgrødens navn i rækken, på pc og mobil.
- Skærmbilleder: `screenshots/p14-blandinger-{pc,mobil}.png`, `p14-forslag-{pc,mobil}.png`, `p14-taget-{pc,mobil}.png`.

## P15: husdyrgødningens art og bedriftens husdyrgødning (14. december 2026)

- Nye tests, skrevet først og set fejle: `tests/test_husdyrgoedning.py`:
  - udnyttelseskrav pr. art som i Oversigt 5.6 og som antagelser;
  - art valgt, gættet ud fra navn eller afvist;
  - kravet tæller i kvælstofbalancen og følger en rettet antagelse;
  - husdyrgødning målt pr. ha fra planen;
  - efterafgrødens effekt over og under 80 kg N/ha, også i planen;
  - formularen og Antagelser-siden.
- Fejlen før: husdyrgødning uden egen udnyttelse talte med 100 % (testen viste 616 kg i stedet for 516).
- I min egen nye test: forklaringen er en liste af sætninger, så hele sætningen sammenlignes; én påstand om den målte
  linje er flyttet til testen med en plan (uden marker er der ingen sæson at måle).
- Hele pakken: **759 bestået, 9 sprunget over**. `ruff check` og `ruff format --check` rene.
- Skærmbilleder: `screenshots/p15-husdyrart-{pc,mobil}.png`, `p15-antagelser-{pc,mobil}.png`.

## P16: Afgrødeplan enklere, vandingsnorm, vandingens pris og kvælstofregnskab (14. december 2026)

- Nye tests: `tests/test_afgroedeplan_p16.py`:
  - én sæson vandet, hver gang tærsklen nås (570 mm i 19 vandinger; regn halverer);
  - normen er gennemsnittet af 10 sæsoner og afhænger af afgrøde og jord; uden historik 100 mm, antaget;
  - DMI's tidligere sæsoner hentes én gang (20 opslag, 3.660 værdier);
  - pris: strøm og arbejde med og uden vandingsmaskinens kW, m³/t, timepris eller maskinstation;
  - planen bruger normen og summerer m³, kWh og kr;
  - kvælstofregnskab pr. område og i alt (tildelt, fanget, udvasket, til kysten);
  - "Kan vandes" sættes på Markgrænser og kan ikke fjernes, mens et område vandes;
  - siden: knapper én gang øverst, efterafgrøde-dropdown med blandingerne først, formlerne, "Hent vejret fra DMI";
  - vandingsmaskinens strøm og vand i formularen.
- Ændrede tests, fordi kravet er ændret: se listen i `docs/status-p16.md`.
- Skærmbilleder: `screenshots/p16-afgroedeplan-{pc,mobil}.png`, `p16-udregning-{pc,mobil}.png`,
  `p16-markgraense-{pc,mobil}.png`.

## P17: vandingsplan med datoer i Driftsplan (14. december 2026)

- Nye tests: `tests/test_vandingsplan_p17.py`: datoer fra DMI's historik og ellers skabelonens vindue; én kørsel pr.
  vanding og ingen ændring ved anden kørsel; område der ikke vandes mister planens vandinger; egne og udførte
  vandinger tæller og bliver; sæsonen i gang flytter planen efter balancen og "I dag" fortæller det; kø på
  vandingsmaskinen; "Lav kørsler fra skabelonerne" bruger planen; morgenjobbets tidspunkt; DMI nede; siderne.
- Ændret test: se `docs/status-p17.md`.
- Skærmbilleder: `screenshots/p17-driftsplan-{pc,mobil}.png`, `p17-idag-{pc,mobil}.png`,
  `p17-afgroedeplan-{pc,mobil}.png`.
