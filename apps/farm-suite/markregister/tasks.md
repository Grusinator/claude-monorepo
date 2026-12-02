# Markregister – backlog

> **Under revision:** `produktplan.md` (v0.3) foreslår en ny model (ejendom og matrikler, sæson, dyrkningsområder, sammensætninger, kørsler) og en ny GUI.
> Når PO har godkendt den, skrives denne backlog om. Færdige opgaver nedenfor gælder stadig.

**Størrelse:** S ≈ ½ dag, M ≈ 1–2 dage, L ≈ 3–5 dage.
Acceptkriterierne (AC) er skrevet så de kan blive til automatiske tests (pytest + httpx mod en test-DB med PostGIS).
"Mark A" er en testmark i fixtures på 10,00 ha.

## Milepæle
| Milepæl | Indhold | Kan bruges til |
|---|---|---|
| **M1 Fundament** | E0 | App kører i compose med DB, health og backup |
| **M2 Marker og striber** | E1, E1b, E2 | Overblik over marker, striber og afgrøder pr. år |
| **M3 Daglig log** | E3, E4, E5, T10.1, T8.1 | Erstatter papir og notesbog fra sæsonen 2027 |
| **M4 Kørespor og data** | E9, E6, E7, E8 | Kørespor fra AgOpenGPS bliver til aktiviteter. Eksport og API til de andre moduler. |

M3 skal være klar til forårsarbejdet 2027, så hele sæsonen 2027 bliver registreret digitalt.

---

## E0 – Fundament

### T0.1 Beslutningsnotater (S) – *beslutningerne er truffet*
**Løsning:** Skriv beslutningerne ned, så de ikke bliver taget op igen:
- `decisions/001-eget-system.md`: Vi bygger selv i Python. farmOS (GPL, PHP/Drupal) bliver hverken forket eller integreret,
  men vi låner dets model med "ting med geometri" og "hændelser på dem".
- `decisions/002-web-pwa.md`: Web-app, der er lavet til mobil først (PWA). Ingen desktop-app.
**AC:**
- [x] Begge notater findes og har sektionerne kontekst, beslutning, konsekvenser og alternativer.

### T0.2 App-skelet (M)
**Løsning:** Kopiér `apps/demo-api`. Tilføj `postgis/postgis:16`-service, `compose.yaml`, `.env.example`, Alembic og port 8001.
Medtag i root `compose.yaml` og app-tabellen.
**AC:**
- [x] `docker compose up --build markregister` starter app og DB uden fejl.
- [x] `GET /health` returnerer 200 og `{"status":"ok","db":"ok"}`, når DB kører.
- [x] `GET /health` returnerer 503 og `"db":"error"`, når DB er stoppet.
- [x] Containeren kører som en non-root bruger (`docker compose exec markregister id -u` ≠ 0).
- [x] `.env` er i `.gitignore`. `.env.example` indeholder alle variabler uden hemmeligheder.
- [x] `uv run pytest` kører grønt i en ren checkout.

### T0.3 Datamodel og migrationer (M)
**Løsning:** SQLAlchemy-modeller for kernen (bedrift, mark, markversion, delareal, afgrøde, afgrødevalg). Alembic-migration 0001.
Geometri `MULTIPOLYGON, 25832`. Senere features tilføjer deres egne tabeller i egne migrationer.
**AC:**
- [x] `alembic upgrade head` på en tom DB opretter kernetabellerne. `alembic downgrade base` fjerner dem igen.
- [x] En MarkVersion med en polygon på 100 × 1000 m i EPSG:25832 får `areal_ha = 10.00` (beregnet af DB).
- [x] Der kan ikke oprettes to MarkVersion for samme mark og år (unik constraint giver fejl).
- [x] Der kan ikke oprettes et afgrødevalg med en afgrødekode, der ikke findes (FK-fejl).
- [x] Ugyldige geometrier (selvskærende) afvises af databasen.
- [x] Modellerne og migrationerne er ens (autogenerate finder ingen forskelle).
- [x] Containeren kører migrationerne, når den starter.

### T0.4 Login: personlige brugere med kodeord + 2FA (L) – færdig 2026-12-02
**Løsning (som bygget):** argon2id-kodeord, obligatorisk TOTP (krypteret med Fernet-nøgle fra `.env`) og 10 gendannelseskoder
(HMAC med samme nøgle). Sessioner gemmes i DB som hash af token. Kodeord + kode giver en ny session (`__Host-session`), så
login-trinnets token (`__Host-login`) aldrig bliver til en session. CSRF-token pr. session, og double-submit cookie på login-formularen.
Låsning pr. indtastet e-mail (5 fejl) og pr. IP (20 fejl) inden for 15 min, med stigende låsetid 1, 5 og 30 min.
**Ændret i forhold til udkastet:**
- 2FA sættes op, når brugeren oprettes (`markregister opret-bruger` viser QR-koden i terminalen), og ikke ved første login.
  Ellers kan den, der først kender kodeordet, sætte sin egen 2FA op.
- Låsevinduet er 15 min i stedet for 1 min. Ellers kan man gætte 4 gange i minuttet uden at blive låst.
- `udfoert_af` på aktiviteter testes i T4.1, når aktiviteter findes. Offline-køen ved udløbet session testes i T4.5.
**AC:**
- [x] Alle sider og API-kald undtagen `/health`, `/login` og statiske filer returnerer 401 (API) eller redirect til `/login` (HTML) uden gyldig session. API-dokumentationen er slået fra indtil T7.1.
- [x] Et login med korrekt kodeord, men uden en gyldig TOTP-kode, giver ingen session.
- [x] En TOTP-kode kan ikke genbruges inden for sit tidsvindue (replay-test).
- [x] En gendannelseskode virker præcis én gang.
- [x] Efter 5 fejl på en konto låses den i 1 min, derefter 5 min, derefter 30 min. Svaret er 429. En korrekt kode under lockout giver stadig 429.
- [x] Fejlbeskeden er den samme for ukendt bruger, forkert kodeord og forkert kode, og svartiden afviger < 50 ms (ingen brugeroptælling). Ukendte e-mails låses på samme måde.
- [x] Et POST fra browseren uden et gyldigt CSRF-token giver 403.
- [x] Session-cookien har attributterne `Secure`, `HttpOnly`, `SameSite=Lax` og præfikset `__Host-`.
- [x] Session-ID'et skiftes ved login (test for session fixation). Kun en hash af tokenet gemmes.
- [x] Når en session logges ud via "Mine sessioner", afvises den ved næste kald. Man kan ikke logge andres sessioner ud. En deaktiveret bruger afvises med det samme.
- [x] Sessioner udløber efter 30 dages inaktivitet og senest efter 90 dage.
- [x] Kodeordet "password123456" og ethvert kodeord under 12 tegn afvises. Kodeord gemmes som argon2id, og TOTP-nøglen gemmes krypteret.
- [x] Ingen kodeord, TOTP-hemmeligheder, koder eller session-tokens i logs.
- [x] Login-hændelser (fejl, kodeord ok, login) står i auditloggen med brugeren.
- [x] `markregister opret-bruger` beder om kodeordet interaktivt og afviser `--kodeord` som argument.
- [ ] *Flyttet til T4.1:* En aktivitet, som bruger B opretter, har `udfoert_af = B`.
- [ ] *Flyttet til T4.5:* Offline-køen mister intet, når sessionen er udløbet.

### T0.8 HTTPS på det lokale wifi (S) – færdig 2026-12-02
**Løsning (som bygget):** Caddy (`caddy:2-alpine`) foran appen med `tls internal` (Caddys egen lokale CA) for `localhost` og
`MARKREGISTER_LAN_HOST` (i dag pc'ens wifi-IP `192.168.32.8`). Rodcertifikatet hentes over http på `/markregister-ca.crt`.
Vejledning til telefoner: [`docs/telefon-opsaetning.md`](docs/telefon-opsaetning.md). Appen sætter selv security headers,
afviser ukendte Host-headers og stoler kun på `X-Forwarded-*` fra Dockers interne net. PWA: manifest, ikoner, service worker
og en offline-side. Sider med data caches aldrig.
**AC:**
- [x] Fra en enhed på samme wifi kan `https://<server-ip>` åbnes med et certifikat, der verificeres mod den lokale CA. Testet fra pc'en via wifi-adressen (e2e) og manuelt fra en Android-telefon 2026-12-02: ingen advarsel efter installation som CA-certifikat.
- [x] Appen kan installeres (Edge melder ingen installability-fejl), service workeren er aktiv, og offline-siden vises uden net.
- [x] `http://` omdirigeres til `https://` (308). Undtagelsen er hentning af CA-certifikatet.
- [x] Appen og DB lytter kun på 127.0.0.1. Kun Caddy er eksponeret (80/443).
- [x] Security headers er sat på alle svar (HSTS, CSP uden inline-scripts, X-Frame-Options, nosniff, Referrer-, Permissions- og COOP-policy). Ukendte værter giver 400. Ingen `server`-header.
**Kendt begrænsning:** Docker Desktop på Windows skjuler klientens IP. Alle telefoner ser ud til at komme fra `172.23.0.1`.
Konsekvens: "Mine sessioner" viser den adresse, og IP-låsningen (20 fejl på 15 min) gælder alle enheder samlet.
Det forsvinder, når stakken kører på Linux (VM, NAS eller lille server).

### T0.6 Domæne, offentlig HTTPS og eksponering (M) – *udskudt: når appen skal bruges uden for wifi*
**Løsning:** Køb et domæne (fx `mark.<jeresdomæne>.dk`). Anbefalet: **Cloudflare Tunnel** (`cloudflared` som en container i compose).
Den kræver ingen åbne porte i routeren, virker med en dynamisk IP, og HTTPS-certifikatet håndteres automatisk.
Alternativet er **Caddy** med Let's Encrypt. Det kræver port 443 åben, port forwarding og dynamisk DNS, men der er ingen tredjepart, der ser trafikken.
Valget og begrundelsen skrives i `decisions/004-eksponering.md`.
Uanset valg:
- Security headers på alle svar: HSTS (1 år), Content-Security-Policy (kun egne scripts + kortfliser), `X-Content-Type-Options`,
  `Referrer-Policy`, `frame-ancestors 'none'`.
- Kun HTTPS. HTTP omdirigeres. DB og app er ikke eksponeret direkte (kun via tunnel/proxy).
- Uvedkommende værter afvises (`TrustedHostMiddleware`).
**AC:**
- [ ] Fra en telefon på mobildata (wifi slået fra) kan `https://mark.<domæne>` åbnes, man kan logge ind med 2FA, og appen kan lægges på hjemmeskærmen.
- [ ] `http://` omdirigeres med 301/308 til `https://`.
- [ ] SSL Labs-testen giver karakter A eller bedre.
- [ ] securityheaders.com giver karakter A eller bedre.
- [ ] En portscanning af den offentlige IP viser ingen åbne porte til DB eller app. Med Cloudflare Tunnel er der ingen åbne porte overhovedet.
- [ ] En request med en forkert `Host`-header giver 400.
- [ ] En OWASP ZAP baseline-scan mod staging giver ingen fund med risiko High. Scanningen kører i CI eller som et script.

### T0.7 Passkeys (M, efter MVP)
**Løsning:** WebAuthn-login (Face ID/fingeraftryk på telefonen) som et alternativ til kodeord + TOTP. Det er hurtigere i marken og beskytter mod phishing.
**AC:**
- [ ] En bruger kan registrere en passkey efter at have logget ind med kodeord + 2FA, og derefter logge ind med passkeyen alene.
- [ ] En passkey kan fjernes under "Mine sessioner og nøgler".

### T0.5 Backup og restore (S) – færdig 2026-12-02
**Løsning (som bygget):** `scripts/backup.py` og `scripts/restore.py` (Python, kører på værten med Docker). En backup er én
datomærket mappe med databasen (`pg_dump -Fc`), Caddys data (den lokale CA, som telefonerne stoler på), en kopi af `.env`
(den hemmelige nøgle til 2FA) og et manifest med rækketal og SHA-256 for hver fil. Gendannelse tjekker først alle filer,
erstatter så database, CA og `.env` (den gamle `.env` gemmes) og sammenligner rækketal med manifestet.
Volumenerne har nu faste navne, så compose fra repo-roden og fra app-mappen bruger de samme data.
**AC:**
- [x] Backup → slet alle volumener → gendan → antal rækker i alle tabeller er det samme som før (og CA og `.env` er tilbage).
- [x] Backupmappens navn indeholder dato og tid (`markregister-YYYYMMDD-HHMMSS`).
- [x] En beskadiget eller ufuldstændig backup afvises, før noget ændres.
- [x] Gamle backups ryddes op: de nyeste 30 beholdes (`--keep`).
- [x] Testen sletter aldrig de rigtige data (eget compose-projekt med egne volumener).
**Ikke automatiseret:** backuppen kører, når man starter den. Hvis den skal køre hver nat via Windows' Opgavestyring, og kopien
skal ligge et andet sted end på pc'en, er det et valg for product owner.

---

## E1 – Marker

### T1.1 Import af afgrødekoder (S) – færdig 2026-12-02
**Løsning (som bygget):** SGAV's PDF "Oversigt over afgrødekoder til Fællesskema 2026" er konverteret til
`src/markregister/data/afgroedekoder-2026.csv` (320 koder) med `scripts/afgroedekoder_fra_pdf.py`. Hver kode får en af appens
afgrødegrupper. Grupperne er udvidet med kartofler, roer, frugt og bær, skov og natur. `markregister import-afgroeder` importerer
den medfølgende liste (eller `--fil`), og containeren kører importen ved hver opstart.
**AC:**
- [x] `markregister import-afgroeder fil.csv` indlæser alle rækker. En gentagen kørsel giver ingen dubletter (upsert på kode).
- [x] Ukendte grupper, manglende kode eller navn, dubletter og forkerte ja/nej-værdier giver en fejl med linjenummer, og intet bliver gemt (alle linjer valideres, før noget skrives).
- [x] Koder, der ikke er i filen, slettes ikke (de kan være i brug).
**Bemærk:** Efterafgrøder står ikke i listen. De anmeldes separat i fællesskemaet, så T2.1 skal have sin egen liste over efterafgrødetyper.

### T1.2 Import af marker fra fil (M) – færdig 2026-12-02
**Løsning (som bygget):** Adapteren `adapters/geofil.py` (pyogrio + pyproj) læser shapefil i zip, GeoJSON, GML og GeoPackage og
omregner til EPSG:25832. Uploaden gemmes som en ventende import. På forhåndsvisningen vælges, hvilke felter der er marknummer og
navn (gættes ud fra kolonnenavne), og man ser areal og status for hver figur, før noget gemmes. Hver ny mark får én markversion
for året og ét delareal, der dækker hele marken (grundlaget for striber, T1.7).
**AC:**
- [x] En shapefil-zip med 3 polygoner i EPSG:25832 bliver til 3 marker med MarkVersion for det valgte år (og ét delareal hver).
- [x] En GeoJSON i WGS84 (EPSG:4326) gemmes i 25832, og arealet afviger < 0,1 % fra referencearealet.
- [x] Ugyldige polygoner (selvskærende) repareres (`make_valid`) og markeres med en advarsel. Figurer, der ikke er flader, eller som mangler marknummer, og dubletter af marknumre vises og springes over med en begrundelse.
- [x] Hvis marknr allerede findes i året, vælger brugeren "spring over" (standard) eller "erstat grænsen". Der sker ingen stille overskrivning. En mark, der er delt i striber, overskrives aldrig fra en fil.
- [x] En shapefil uden .prj afvises med en klar besked. (GeoJSON uden CRS er WGS84 ifølge standarden.)
- [x] Zip-filer med stier uden for mappen, uden kortdata eller med flere datasæt afvises. Højst 20 MB.
- [x] En anden bruger kan hverken se eller bekræfte min import.

### T1.3 Hent marker fra offentlig WFS (M, kan udskydes)
**Løsning:** Hent markpolygoner fra SGAV's/Dataforsyningens offentlige markkort via WFS, filtreret på en bounding box eller markblok.
Undersøg først, hvilket dataset og hvilke attributter (CVR?) der er offentligt tilgængelige.
**AC:**
- [ ] Med en markbloks nummer hentes de marker, der ligger i blokken, og vises som forslag. Intet gemmes før brugeren bekræfter.
- [ ] Hvis tjenesten er nede (timeout 10 s), vises en fejlbesked, og appen fortsætter med at virke.
- [ ] Testen kører mod et optaget WFS-svar (fixture) og ikke mod den rigtige tjeneste.

### T1.4 Kortvisning og redigering (M) – færdig 2026-12-02
**Løsning (som bygget):** `/kort` med Leaflet 1.9.4 og Leaflet-Geoman 2.20.8, begge lagt i appen (`static/vendor/`).
Baggrundskort: OpenStreetMap og, når `MARKREGISTER_DATAFORSYNINGEN_TOKEN` er sat, luftfoto fra Dataforsyningen som standardlag.
Adressen til luftfoto er en indstilling, fordi Dataforsyningen ændrede sine adresser i 2025. `markregister tjek-ortofoto`
henter én flise og siger, om adresse og token virker. Nye marker tegnes som polygon og gemmes via `POST /api/marker`. Grænser
rettes ved at trække i punkterne og gemmes via `PUT /api/marker/{id}/geometri` (bruger `delarealer.set_boundary`).
**AC:**
- [x] `/kort?aar=2027` viser alle aktive marker for 2027 med marknr som label.
- [x] En ny polygon, der overlapper eksisterende marker med mere end 1 % af sit areal, giver en advarsel (med hvilke marker og hvor meget), før den gemmes.
- [x] Når en geometri rettes, opdateres arealet, delarealerne følger med (T1.7), og ændringen skrives i auditloggen med areal før og efter.
- [x] Siden kan bruges på en skærm, der er 375 px bred: kortet fylder bredden, og der er ingen vandret scroll (tjekket i Edge).
- [ ] *Manuelt, når der er en token:* luftfoto vises. Kør `markregister tjek-ortofoto` og ret evt. `MARKREGISTER_ORTOFOTO_URL`.

### T1.5 Nyt år (S) – færdig 2026-12-02
**Løsning (som bygget):** Marklisten tilbyder "Opret 2028 ud fra 2027". Et tomt år tilbyder "Kopiér markerne fra <forrige år>".
Aktive marker får samme grænse i det nye år. Afgrøder kopieres ikke, de planlægges for hvert år. Skrives i auditloggen.
**AC:**
- [x] Når der findes 5 aktive og 1 inaktiv mark i 2027, opretter kørslen 5 MarkVersion for 2028 med samme geometri.
- [x] En gentagen kørsel ændrer intet (idempotent). Siden fortæller, hvor mange der fandtes i forvejen.
- [x] Ændringer i en geometri i 2028 påvirker ikke 2027.

### T1.6 Markliste (S) – færdig 2026-12-02
**AC:**
- [x] `/marker?aar=2027` viser marknr, navn, areal (2 decimaler, dansk format) og sum af areal nederst, sorteret naturligt (1, 2, 10).
- [x] Summen af areal er lig `SUM(areal_ha)` for året i DB.
- [x] `GET /api/marker?aar=2027` returnerer de samme data som GeoJSON FeatureCollection (WGS84).
- [ ] Kolonnen "Afgrøde" viser "–", indtil afgrødevalg findes (T2.1).

---

## E1b – Delarealer og striber

Bedriften dyrker ofte flere smalle striber med forskellige afgrøder i samme mark. Opdelingen skal være hurtig at lave og rette.

### T1.7 Delarealer som grundmodel (M) – færdig 2026-12-02
**Løsning (som bygget):** `delarealer.py` har reglen og operationerne, som striber (T1.8, T1.9) og kortredigering (T1.4)
bygger på: `new_version` (en ny markversion med ét delareal over hele marken, bruges af importen), `check_partition`
(dækning uden huller og overlap), `replace_parts` (ny opdeling) og `set_boundary` (ny ydre grænse). Tolerance 0,01 ha.
**AC:**
- [x] En ny mark på 10,00 ha får automatisk ét delareal på 10,00 ha.
- [x] Summen af delarealernes areal er altid lig markens areal (±0,01 ha). En opdeling, der efterlader huller, overlapper eller går uden for marken med mere end 0,01 ha, afvises, og den gamle opdeling bevares.
- [x] Når markens ydre grænse rettes, og den har ét delareal, følger delarealet med. Har den flere, beskæres de til den nye grænse med en advarsel. Nyt areal lægges til det delareal, det grænser mest op til, og et delareal uden for grænsen fjernes, også med en advarsel.
- [x] Delarealer med en afgrøde registreret bliver hverken erstattet af en ny opdeling eller fjernet af en ny grænse.

### T1.9 Del en mark med en tegnet linje, og flet striber (M) – færdig 2026-12-02 (prioriteret frem for T1.8)
Striberne er sjældent præcist lige brede. Det er nemmere at tegne skellet, hvor det faktisk er, og senere se det ud fra såsporet.
**Løsning:** På kortet: vælg en mark → "Del mark" → tegn én eller flere linjer, der snapper til markens kanter og hjørner
(Geoman-snap). Serveren deler i EPSG:25832. Linjens ender forlænges 2 m, så en linje, der er snappet til kanten, krydser sikkert.
Du ser en forhåndsvisning med navn og areal for hver stribe, før der gemmes. "Flet" samler to nabostriber. Senere snapper linjen også
til importerede GPS-spor (T9.5).
**AC:**
- [x] En linje tegnet tværs over marken deler den i to. Flere linjer giver flere striber. Summen af striberne er markens areal (T1.7).
- [x] En linje, der ikke krydser marken helt, afvises med en forklaring. Det samme gælder en deling, der giver et stykke under 50 m² (typisk en tegnefejl).
- [x] En linje, der slutter præcist på kanten (snappet), virker (endeforlængelse).
- [x] Striberne navngives `3a`, `3b` … i rækkefølge på tværs af den første linje.
- [x] Forhåndsvisningen gemmer intet.
- [x] To nabostriber kan flettes til én. Striber, der ikke grænser op til hinanden, kan ikke flettes.
- [x] En mark, hvis striber har registreret afgrøde eller markarbejde (senere også høst), kan ikke deles eller flettes, og en ny grænse kan ikke skære en sådan stribe væk. Brugeren får besked om at ændre opdelingen for næste år i stedet.
- [x] Kortet viser striberne med navn, når en mark er delt.

### T1.8 Del i parallelle striber ud fra bredder (M) – *udskudt (PO 2026-12-02)*
Hjælpeværktøj, hvis der bliver behov: en retning og en liste af bredder i meter (fx `12, 12, 24, rest`) giver parallelle linjer, som så
bruges som i T1.9. Acceptkriterierne fra første udkast gælder, hvis den tages op igen.

### T1.10 Navngiv og vis striber (S) – færdig 2026-12-02 (sædskiftematrix kommer med T2.2)
**Løsning (som bygget):** Marksiden `/marker/{id}?aar=` viser hver stribe med navn, areal og afgrøde, og striben kan omdøbes.
Kort og markliste viser striberne. Kortet farver efter afgrødegruppe med en forklaring.
**AC:**
- [x] Delarealer får automatiske navne (`3a`, `3b` … for mark 3, T1.9), som kan omdøbes. Navne skal være unikke i marken, ikke tomme og højst 50 tegn. Omdøbning skrives i auditloggen.
- [x] Kortet viser delarealerne med afgrødens farve og navn. Marklisten viser en række pr. stribe, grupperet under marken.
- [ ] Sædskiftematrixen viser en række pr. delareal (T2.2).

### T1.11 Opdeling følger med til næste år (S) – færdig 2026-12-02
**AC:**
- [x] "Opret nyt år" (T1.5) kan vælge "behold opdeling" eller "hele marken som ét delareal". Standard er "behold opdeling". Striberne beholder navn og rækkefølge.
- [x] Ændringer i opdelingen i det nye år påvirker ikke det gamle år.

---

## E2 – Sædskifte

### T2.1 Afgrøde pr. delareal pr. år (S) – færdig 2026-12-02
**Løsning (som bygget):** Hver stribe har sin egen formular på marksiden: hovedafgrøde (SGAV-kode, de afgrøder bedriften har brugt
står øverst), sort, rækkeafstand og efterafgrøde. **Efterafgrøde er tekst med forslag**, fordi efterafgrøder ikke står i
SGAV's liste over afgrødekoder. Kan erstattes af en kode, når den officielle liste over efterafgrødetyper er importeret.
Feltet "økologisk" er droppet, fordi bedriften ikke er økologisk (kan komme med en senere omlægning).
**AC:**
- [x] Man kan sætte hovedafgrøde, sort, rækkeafstand og efterafgrøde for en stribe i 2027.
- [x] Et nyt valg erstatter det gamle (højst ét afgrødevalg pr. stribe). Afgrøden kan også fjernes.
- [x] Ændringen står i auditloggen med før og efter.
- [x] Ugyldige værdier (ukendt kode, rækkeafstand uden for 5–300 cm, for lange tekster) afvises med en besked på striben, og intet gemmes.

### T2.2 Sædskiftematrix (M)
**Løsning:** En tabel med marker som rækker og de sidste 5 år + næste år som kolonner, farvet efter afgrødegruppe. Klik på en celle redigerer den.
**AC:**
- [ ] For en mark med data i 2023–2027 vises 5 udfyldte celler og en tom celle for 2028.
- [ ] Cellerne har en farve pr. afgrødegruppe og en tekstlabel (ikke kun farve, for tilgængelighed).

### T2.3 Sædskifteadvarsler (S)
**Løsning:** Simple regler i kode. Reglerne skal være nemme at udvide.
**AC:**
- [ ] Bælgsæd på samme mark mindre end 4 år efter sidste bælgsæd giver advarslen "kort interval for bælgsæd".
- [ ] Samme hovedafgrøde 3 år i træk giver en advarsel.
- [ ] Advarslerne blokerer ikke for at gemme.

---

## E3 – Input-katalog

### T3.1 CRUD for input (S) – færdig 2026-12-02
**Løsning (som bygget):** `/inputs` ("Frø og gødning"): typerne frø/udsæd, gødning (N, P, K %), kalk, plantebeskyttelse og andet, hver
med en standardenhed. Databasen kræver reg.nr. på plantebeskyttelsesmidler.
**AC:**
- [x] Man kan oprette frø, gødning (med N/P/K %), kalk, plantebeskyttelsesmiddel (krav: reg.nr) og andet.
- [x] Et plantebeskyttelsesmiddel uden reg.nr afvises med 422.
- [x] Et input, der er brugt i en aktivitet, kan ikke slettes. Det arkiveres, så det ikke vises i nye valg, men stadig står i historikken. Ubrugte input slettes.

### T3.2 Husdyrgødning og andre organiske gødninger (S)
**AC:**
- [ ] Man kan angive total-N og udnyttelsesprocent (fx kvæggylle) som felter.
- [ ] Udnyttet N pr. ha beregnes som `maengde × total_N × udnyttelse / areal` og vises med 1 decimal.

---

## E4 – Aktiviteter (kernen)

### T4.1 Registrer aktivitet på én mark (M) – færdig 2026-12-02
**Løsning (som bygget):** `/log/ny` i to trin: hvad og hvilken mark → formular med dato, striber (alle valgt som standard), areal
(tom = de valgte striber), typefelter, op til tre input-linjer (dosis pr. ha *eller* i alt), maskine og note. Arbejdet gemmes pr.
stribe (et mindre areal fordeles forholdsmæssigt), med den indloggede bruger og et klient-id, så samme formular ikke gemmes to gange.
`/log` viser året med nyeste øverst.
**AC:**
- [x] Sprøjtning på mark A med 0,5 l/ha middel X på hele marken (10 ha) gemmes med en totalmængde på 5,0 l.
- [x] Angiver man i stedet totalmængden 4,0 l på 8 ha, beregnes dosis til 0,5 l/ha.
- [x] Et behandlet areal større end de valgte striber afvises med 422.
- [x] Typen "sprøjtning" kræver mindst én input-linje med et plantebeskyttelsesmiddel. Uden den afvises den.
- [x] En dato i fremtiden giver en advarsel, ikke en fejl.
- [x] Formularen kan udfyldes og sendes på en 375 px skærm uden vandret scroll (Edge, `scripts/screenshot_log.py`).
- [x] *Fra T0.4:* En aktivitet, som bruger B opretter, har `udfoert_af = B`.
- [x] Samme formular sendt to gange gemmes én gang.

### T4.2 Samme aktivitet på flere marker (S)
**AC:**
- [ ] Når Mark A og B vælges med samme dosis, oprettes 2 aktiviteter, hver med korrekt totalmængde ud fra sit eget areal.
- [ ] Fejler den ene mark validering, gemmes ingen af dem (én transaktion).

### T4.3 Aktivitetsliste og -redigering (S)
**AC:**
- [ ] `/aktiviteter?aar=2027&mark=A&type=sproejtning` filtrerer korrekt (test med 3 typer og 2 marker).
- [ ] Redigering gemmer den gamle værdi i auditloggen. Sletning er en blød sletning (skjult, men den ligger stadig i DB og audit).

### T4.4 Planlagt eller udført (S)
**Løsning:** Status `planlagt|udfoert` på aktivitet. Planlagte aktiviteter tæller ikke med i journaler og eksport.
**AC:**
- [ ] En planlagt gødningsudbringning tæller ikke med i næringsstofoversigten (T6.3). Når den markeres udført, tæller den med.
- [ ] Når en planlagt aktivitet markeres udført, kan dato og mængde rettes.

### T4.5 Registrering uden net (M) – *vigtig, fordi der bruges mobildata i marken*
**Løsning:** Gør appen til en PWA. Formularen gemmes lokalt (IndexedDB) uden net og sendes, når der igen er forbindelse.
**AC:**
- [ ] I offline-tilstand (Playwright `context.setOffline(true)`) kan en aktivitet gemmes, og den vises som "afventer".
- [ ] Når forbindelsen kommer tilbage, sendes den automatisk og findes derefter i DB præcis én gang (idempotent med et klient-UUID).

### T4.6 Detaljer for jordbearbejdning og såning (S) – færdig 2026-12-02 (filter i listen kommer med T4.3)
**AC:**
- [x] Jordbearbejdning kræver redskab og kan have dybde (0–100 cm) og "vender jorden" (ja/nej). Plov er som standard "vender jorden = ja", andre redskaber "nej". Kan overstyres.
- [x] Såning kan have udsædsmængde (kg/ha eller frø/m²), sort, parti/leverandør og rækkeafstand (cm). **Vælges afgrøden ved såningen, sættes den (med sort og rækkeafstand) på de valgte striber**, uden at en efterafgrøde, der allerede er sat, mistes.
- [ ] Listen over aktiviteter kan filtreres på "vender jorden" (T4.3).

---

## E5 – Høst

### T5.1 Registrer høst (S)
**AC:**
- [ ] Høst af 52,0 t ved 18 % vand på Mark A (10 ha) giver et udbytte på 5,2 t/ha og 4,96 t/ha ved 14 % vand (normaliseret: `t × (100−vand)/(100−14)`).
- [ ] Flere læs på samme mark og år lægges sammen.
- [ ] Afgrøden er som default sædskiftets hovedafgrøde for året, men kan ændres.

### T5.2 Udbyttehistorik (S)
**AC:**
- [ ] `/marker/A/udbytte` viser t/ha pr. år og afgrøde for alle år med høstdata.
- [ ] `GET /api/marker/A/udbytte` returnerer de samme tal som JSON.

---

## E6 – Eksport og dokumentation

### T6.2 Markplan og markoversigt (S)
**AC:**
- [ ] Eksporten indeholder pr. mark: marknr, areal, afgrødekode og navn, efterafgrøde og økologi. Summen af areal svarer til marklisten.
- [ ] CSV'en bruger UTF-8 med BOM, semikolon som separator og decimalkomma (så den åbner korrekt i dansk Excel).

### T6.3 Næringsstofoversigt pr. mark (M)
**Løsning:** Sum af tilført N (total og udnyttet), P og K pr. mark og år ud fra aktiviteter og inputs.
Grundlag for gødningsregnskab og det kommende N-register. Ingen beregning af kvoter i MVP.
**AC:**
- [ ] 2 gødningsaktiviteter på Mark A (100 kg N og 50 kg N total) giver 15,0 kg N/ha total.
- [ ] Bælgsæd og efterafgrøder vises som afgrødeinfo, ikke som N-tilførsel.
- [ ] Tallene stemmer med en håndberegning for testdatasættet (golden file).

### T6.4 Fuld dataeksport (S)
**AC:**
- [ ] `markregister export --format zip` laver en zip med CSV for alle tabeller og GeoJSON for alle MarkVersion.
- [ ] En import af zip'en i en tom DB (T0.5-restore eller et import-script) giver identiske rækketal.

---

## E7 – API til andre moduler

### T7.1 Læse-API (S)
**AC:**
- [ ] OpenAPI-dokumentationen er tilgængelig på `/docs` (efter login).
- [ ] Endpoints for marker (GeoJSON), sædskifte, aktiviteter og høst kan filtreres på år og mark.
- [ ] API-nøgle via header `X-API-Key` giver læseadgang uden session. En forkert nøgle giver 401.
- [ ] API-nøgler oprettes pr. modul via CLI, vises kun én gang, gemmes hashet i DB og kan tilbagekaldes. En tilbagekaldt nøgle giver 401.
- [ ] API-nøgler er underlagt samme rate limiting som login.
- [ ] Skrivekald med kun en API-nøgle giver 403.

---

## E8 – Datakvalitet

### T8.1 Auditlog (S)
**AC:**
- [ ] Oprettelse, ændring og sletning af Mark, MarkVersion, Saedskifte, Aktivitet og Hoest giver en række i AuditLog med før- og efterværdier som JSON.
- [ ] AuditLog kan ikke ændres via app eller API (der findes intet endpoint, og test bekræfter 404/405).

### T8.2 Datatjek (S)
**Løsning:** Siden "Mangler" viser huller i data.
**AC:**
- [ ] Det vises, hvis marker i året mangler en hovedafgrøde.
- [ ] Det vises, hvis en mark med en afsluttet sæson mangler høstregistrering.
- [ ] Det vises, hvis en sprøjtning har en ukendt eller arkiveret reg.nr.

---

## E9 – Kørespor fra GPS (AgOpenGPS)

Kørespor er data om, *hvor* der faktisk er kørt. Med dem kan arealet af en aktivitet registreres automatisk i stedet for at blive tastet,
og senere kan det bruges til at sammenholde udbytte med tiltag i de enkelte dele af marken.

### T9.1 Spike: AgOpenGPS' filformat (S)
**Løsning:** Kør AgOpenGPS i simulatormode, opret en mark og "kør" et par baner. Dokumentér formatet for markmappen
(efter min viden markoplysninger med lokal origo i lat/lon, markgrænse, dækket areal som trekantstrimler, AB-linjer; *verificér*),
og hvordan lokale koordinater regnes om til EPSG:25832.
**AC:**
- [ ] `decisions/003-agopengps-format.md` beskriver filerne, koordinatsystemet og hvilken AgOpenGPS-version der er testet.
- [ ] Mindst én rigtig markmappe fra simulatoren ligger som test-fixture i repoet.

### T9.2 Import af kørespor (M)
**Løsning:** Upload en zip med en AgOpenGPS-markmappe (senere: automatisk sync fra tabletten). Det dækkede areal laves om til
én (multi)polygon (union af trekanterne) og gemmes som `Koerespor` med dato, mark og kilde. Markgrænsen fra AgOpenGPS kan valgfrit bruges
til at opdatere markens geometri.
**AC:**
- [ ] Når fixture-mappen fra T9.1 importeres, gemmes et kørespor, hvis areal afviger < 1 % fra det areal, AgOpenGPS selv viser.
- [ ] Koordinaterne lander på det rigtige sted: sporets centroid ligger inden for den kendte testmark i EPSG:25832.
- [ ] Sporet kobles automatisk til den mark, det overlapper mest med. Overlapper det mere end én mark med > 10 %, spørger appen brugeren.
- [ ] Når samme mappe importeres to gange, oprettes der ingen dublet (hash af filindholdet).
- [ ] En zip, der ikke er en gyldig AgOpenGPS-mappe, afvises med en besked om, hvilken fil der mangler.

### T9.3 Aktivitet ud fra kørespor (S)
**AC:**
- [ ] Fra et importeret spor kan der oprettes en aktivitet, hvor dato og behandlet areal (sporets areal ∩ markens areal) er forudfyldt.
- [ ] Overlap (dobbeltkørsel) vises i procent af markens areal. Testen bruger et spor, der kører 20 % af arealet to gange.
- [ ] Aktivitetens areal kan ikke blive større end markens areal (samme regel som T4.1).

### T9.4 Kørespor på kortet (S)
**AC:**
- [ ] I kortvisningen (T1.4) kan sporene for en valgt aktivitet eller dato slås til som et lag.
- [ ] Et spor på op til 50.000 trekanter vises på under 2 s (det forenkles i backend med `ST_Simplify` til visning, mens originalen bevares).

### T9.5 Del en mark langs et kørespor (S)
**AC:**
- [ ] I "Del mark" (T1.9) snapper delelinjen også til kanten af importerede kørespor, fx såsporets yderste kant mellem to afgrøder.
- [ ] Et kørespor kan vælges som skellinje direkte (sporets kant mod naboafgrøden), uden at tegne.

---

## E10 – Observationer og jordprøver

### T10.1 Observation med foto og position (M)
**Løsning:** Hurtig registrering på mobilen: type (ukrudt, skadedyr, sygdom, vandlidende, andet), tekst, foto og telefonens GPS-position.
Den kobles automatisk til det delareal, punktet ligger i. Det er datamodellens første brug af punkter.
**AC:**
- [ ] En observation med et punkt inde i delareal 3b kobles til 3b. Et punkt uden for alle marker gemmes uden delareal.
- [ ] Et foto på op til 10 MB gemmes, nedskaleres til højst 2000 px, og EXIF-positionen fjernes fra den gemte fil (positionen ligger i DB).
- [ ] Observationer vises som punkter på kortet og kan filtreres på år og type.

### T10.2 Jordprøver (S)
**Løsning:** Import af laboratoriets CSV (format fra det konkrete laboratorium, afklares) og manuel indtastning. Resultater som punkter eller zoner.
**AC:**
- [ ] Et CSV med 20 prøver med koordinater giver 20 jordprøver på kortet med pH, Rt, Pt, Kt og Mgt.
- [ ] Kortet kan farve prøverne efter en valgt værdi (fx pH) med en forklaring.

---

## Udskudt (ikke i nuværende scope)
| Emne | Hvorfor udskudt | Hvad vi gør nu for at holde døren åben |
|---|---|---|
| Sprøjtejournal-eksport | Bedriften sprøjter ikke | Aktiviteter har allerede input med reg.nr, så eksporten kan bygges ovenpå senere. |
| Import af historik (papir eller Mark Online) | Ikke nødvendigt for at komme i gang | T6.4 definerer et CSV-format, som også kan bruges til import. |
| Økologidokumentation (økologikontrol) | Bedriften er ikke økologisk endnu | Input har felter til oprindelse, så det kan bygges, når omlægning bliver aktuel. |
| Registrering uden net (T4.5) | Testfasen kører på wifi | Flyttes frem sammen med T0.6. Klient-UUID på aktiviteter fra start, så sync bliver nem. |
| Sædskifteadvarsler (T2.3), fuld dataeksport (T6.4), API (T7.1) | Først værdi, når der er data eller et andet modul | Kernen er adskilt fra adaptere, så de er nemme at tilføje. |
| Market garden / bede | Fokus er marken først | Bede kan senere blive "ting" med polygoner (se datamodellen). |
| Enkeltplanter (FarmDroid-niveau) | Kommer med robotter | Geometrien i datamodellen er ikke låst til polygoner, så en plante kan blive et punkt. |
| Automatisk sync med tablet/robot | Kræver T9 først | Importen i T9.2 er bygget som en funktion, der kan kaldes fra både upload og sync. |

## Rækkefølge (forslag)
Byg én feature ad gangen. Hver feature er færdig, når dens AC er dækket af automatiske tests, og når en side er dokumenteret med screenshots
i `docs/screenshots/` (se CLAUDE.md for appen).

1. **M1 Fundament:** T0.1 → T0.2 → T0.3 → T0.4 → T0.8 → T0.5
2. **M2 Marker og striber:** T1.1 → T1.2 → T1.7 → T1.6 → T1.4 → T1.9 → T1.10 → T2.1 → T1.5 → T1.11 → T2.2 (T1.8 udskudt)
3. **M3 Daglig log:** T3.1 → T4.1 → T4.6 → T4.2 → T4.3 → T4.4 → T5.1 → T5.2 → T10.1 → T8.1
4. **M4 Kørespor og data:** T9.1 → T9.2 → T9.3 → T9.4 → T10.2 → T6.2 → T6.3 → T8.2 → T3.2
5. **Når appen skal ud af wifi:** T0.6 → T4.5 → T0.7

## Afklaret med product owner
- Flere personer registrerer → personlige logins (T0.4), men ingen roller.
- Testfasen kører kun på det lokale wifi med lokal HTTPS (T0.8). På sigt bruges appen fra mobildata via eget domæne med offentlig HTTPS (T0.6, udskudt),
  og registrering uden net (T4.5) er en del af M3.
- Registrering sker på papir i dag. Der er måske en konsulent (via faderen), der laver fællesskema eller lignende. Det skal afklares,
  men det blokerer ikke for at bygge.
- Bedriften er **konventionel, men sprøjter ikke**. Økologi kan komme senere.
- Målet er på sigt at **erstatte Mark Online**. Byg derfor kernen uafhængigt af integrationer (ports & adapters, se README).
- For nu er appen primært en **log**. Senere bliver den et **analyseværktøj**.
- Marken skal **let kunne deles op i striber** med forskellige afgrøder (E1b): med en tegnet linje med snap (T1.9), ikke bredder (T1.8 udskudt). GPS-spor fra såningen skal senere vise, hvor skellet går (T9.5).
- Auth skal være stærk fra start → kodeord + obligatorisk 2FA, sessioner der kan tilbagekaldes, CSRF og rate limiting (T0.4). Passkeys senere (T0.7).
