# Markregister – backlog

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

### T0.4 Login: personlige brugere med kodeord + 2FA (L)
Appen står åbent på internettet, så login skal være stærkt fra dag ét. Kryptografien bygges ikke selv: brug gennemprøvede biblioteker
(`argon2-cffi`, `pyotp`, og senere `webauthn`).
**Løsning:**
- `Bruger(id, navn, email, kodeord_hash, totp_secret_krypteret, aktiv)`. Kodeord hashes med argon2id. TOTP-hemmeligheden krypteres
  med en nøgle fra `.env`.
- **2FA er obligatorisk** (TOTP, fx med Google Authenticator eller telefonens indbyggede kodeordsmanager). Ved første login skal brugeren scanne en QR-kode.
  Brugeren får 10 engangs-gendannelseskoder, som gemmes hashet.
- **Sessioner gemmes i DB** (så de kan tilbagekaldes). Cookien hedder `__Host-session` og er Secure, HttpOnly og SameSite=Lax.
  En session udløber efter 30 dages inaktivitet og senest efter 90 dage, så man ikke skal logge ind hver dag i marken.
- **CSRF-token** på alle POST/PUT/DELETE fra browseren (htmx sender det som header).
- **Rate limiting og lockout:** pr. bruger og pr. IP, med stigende ventetid.
- Kodeordskrav: mindst 12 tegn og ikke på en lokal liste over de mest brugte kodeord. Ingen krav om specialtegn.
- Brugere oprettes og nulstilles via CLI (ingen e-mail-flow i MVP). Siden "Mine sessioner" viser aktive enheder og kan logge dem ud.
- Login-hændelser (succes, fejl, lockout, ny 2FA) logges i auditloggen med IP og user agent.
- Den indloggede bruger sættes automatisk som `udfoert_af` på aktiviteter og som bruger i auditloggen. Alle brugere har samme rettigheder (ingen roller i MVP).
**AC:**
- [ ] Alle sider og API-kald undtagen `/health`, `/login` og statiske filer returnerer 401 (API) eller redirect til `/login` (HTML) uden gyldig session.
- [ ] Et login med korrekt kodeord, men uden en gyldig TOTP-kode, giver ingen session.
- [ ] En TOTP-kode kan ikke genbruges inden for sit tidsvindue (replay-test).
- [ ] En gendannelseskode virker præcis én gang.
- [ ] Efter 5 fejl på en konto låses den i 1 min, derefter 5 min, derefter 30 min. Svaret er 429. En korrekt kode under lockout giver stadig 429.
- [ ] Fejlbeskeden er den samme for ukendt bruger, forkert kodeord og forkert kode, og svartiden afviger < 50 ms (ingen brugeroptælling).
- [ ] Et POST fra browseren uden et gyldigt CSRF-token giver 403.
- [ ] Session-cookien har attributterne `Secure`, `HttpOnly`, `SameSite=Lax` og præfikset `__Host-` (test læser `Set-Cookie`).
- [ ] Session-ID'et skiftes ved login (test for session fixation).
- [ ] Når en session logges ud via "Mine sessioner", afvises den ved næste kald. En deaktiveret bruger afvises med det samme.
- [ ] Kodeordet "password123456" og ethvert kodeord under 12 tegn afvises.
- [ ] Ingen kodeord, hashes, TOTP-hemmeligheder eller session-ID'er i logs (test fanger al log-output under login).
- [ ] En aktivitet, som bruger B opretter, har `udfoert_af = B`, og auditloggen viser B.
- [ ] `markregister opret-bruger` beder om kodeordet interaktivt (det kan ikke gives som argument, så det ikke havner i shell-historikken).
- [ ] Når offline-køen (T4.5) sendes efter en udløbet session, mistes intet: registreringerne bliver liggende i køen, indtil brugeren har logget ind igen.

### T0.8 HTTPS på det lokale wifi (S) – *testfasen*
I testfasen kører appen kun på det lokale wifi. Login og sikkerhed bygges fuldt ud (T0.4), så kun eksponeringen (T0.6) venter.
Telefoner kræver HTTPS for at PWA, service worker og registrering uden net (T4.5) virker, også på et lokalt net.
**Løsning:** **Caddy** i compose med `tls internal` (Caddys egen lokale CA) foran appen, på et lokalt navn (fx `mark.lan` via routerens DNS,
eller serverens IP). Caddys rodcertifikat installeres én gang på hver testtelefon, og hvordan beskrives i CLAUDE.md.
Når T0.6 laves, skiftes kun Caddy-konfigurationen (eller Caddy erstattes af en tunnel). Appen ændres ikke.
Security headers (HSTS, CSP osv. fra T0.6) og `TrustedHostMiddleware` sættes op allerede nu.
**AC:**
- [ ] Fra en telefon på samme wifi kan `https://mark.lan` (eller `https://<server-ip>`) åbnes uden certifikatadvarsel, når rodcertifikatet er installeret.
- [ ] Appen kan lægges på hjemmeskærmen, og service workeren er registreret (tjek: offline-siden vises med flytilstand slået til).
- [ ] `http://` omdirigeres til `https://`.
- [ ] Appen og DB lytter ikke direkte på værtens netværksinterface. Kun Caddy er eksponeret (`docker compose ps` viser kun Caddys porte).
- [ ] Security headers er sat på alle svar (testet med en automatiseret test mod appen).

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

### T0.5 Backup og restore (S)
**Løsning:** Script `scripts/backup.ps1` med `pg_dump -Fc` til en datomærket fil og `scripts/restore.ps1`. Dokumentér i CLAUDE.md.
**AC:**
- [ ] Backup → slet DB-volumen → restore → antal rækker i alle tabeller er det samme som før.
- [ ] Backupfilens navn indeholder dato og tid (`markregister-YYYYMMDD-HHMM.dump`).

---

## E1 – Marker

### T1.1 Import af afgrødekoder (S)
**Løsning:** Seed-fil (CSV) med fællesskemaets afgrødekoder, navn og gruppe (korn, bælgsæd, græs, grøntsager, efterafgrøde, brak).
Kilden er SGAV's liste for det aktuelle år. Importer med et CLI-kommando, der kan køres igen.
**AC:**
- [ ] `markregister import-afgroeder fil.csv` indlæser alle rækker. En gentagen kørsel giver ingen dubletter (upsert på kode).
- [ ] Ukendte grupper eller en manglende kode giver en fejl med linjenummer, og intet bliver gemt (én transaktion).

### T1.2 Import af marker fra fil (M)
**Løsning:** Upload af GeoJSON, Shapefile (zip) eller GML, som landmanden kan hente fra Internet Markkort/fællesskemaet.
Brug GeoPandas/Fiona. Reprojicér til 25832. Brugeren vælger, hvilke attributter der er marknr og navn.
**AC:**
- [ ] En shapefile-zip med 3 polygoner i EPSG:25832 bliver til 3 marker med MarkVersion for det valgte år.
- [ ] En GeoJSON i WGS84 (EPSG:4326) gemmes i 25832, og arealet afviger < 0,1 % fra referencearealet.
- [ ] Ugyldige polygoner (selvskærende) bliver repareret med `ST_MakeValid` og markeret med en advarsel. Polygoner, der ikke kan repareres, afvises med en besked, der nævner marknr.
- [ ] Hvis marknr allerede findes i året, får brugeren valget "overskriv geometri" eller "spring over". Der sker ingen stille overskrivning.
- [ ] En fil uden en .prj eller CRS afvises med en klar besked.

### T1.3 Hent marker fra offentlig WFS (M, kan udskydes)
**Løsning:** Hent markpolygoner fra SGAV's/Dataforsyningens offentlige markkort via WFS, filtreret på en bounding box eller markblok.
Undersøg først, hvilket dataset og hvilke attributter (CVR?) der er offentligt tilgængelige.
**AC:**
- [ ] Med en markbloks nummer hentes de marker, der ligger i blokken, og vises som forslag. Intet gemmes før brugeren bekræfter.
- [ ] Hvis tjenesten er nede (timeout 10 s), vises en fejlbesked, og appen fortsætter med at virke.
- [ ] Testen kører mod et optaget WFS-svar (fixture) og ikke mod den rigtige tjeneste.

### T1.4 Kortvisning og redigering (M)
**Løsning:** Leaflet med ortofoto (Dataforsyningen) og marker som et lag. Med Leaflet.draw kan man tegne eller rette en mark. Klik viser markkortet.
**AC:**
- [ ] `/kort?aar=2027` viser alle aktive marker for 2027 med marknr som label.
- [ ] En ny polygon, der overlapper en eksisterende mark med mere end 1 % af sit areal, giver en advarsel før den gemmes.
- [ ] Når en geometri rettes, opdateres arealet, og ændringen skrives i auditloggen (se T8.1).
- [ ] Siden kan bruges på en skærm, der er 375 px bred (Playwright-test med mobil-viewport: kortet fylder bredden, og der er ingen vandret scroll).

### T1.5 Nyt år (S)
**Løsning:** Funktionen "Opret 2028 ud fra 2027" kopierer MarkVersion for de aktive marker. Sædskiftet kopieres ikke.
**AC:**
- [ ] Når der findes 5 aktive og 1 inaktiv mark i 2027, opretter kørslen 5 MarkVersion for 2028 med samme geometri.
- [ ] En gentagen kørsel ændrer intet (idempotent).
- [ ] Ændringer i en geometri i 2028 påvirker ikke 2027.

### T1.6 Markliste (S)
**AC:**
- [ ] `/marker?aar=2027` viser marknr, navn, areal (2 decimaler), afgrøde og sum af areal nederst.
- [ ] Summen af areal er lig `SUM(areal_ha)` for året i DB.
- [ ] `GET /api/marker?aar=2027` returnerer de samme data som GeoJSON FeatureCollection.

---

## E1b – Delarealer og striber

Bedriften dyrker ofte flere smalle striber med forskellige afgrøder i samme mark. Opdelingen skal være hurtig at lave og rette.

### T1.7 Delarealer som grundmodel (M)
**Løsning:** Hver MarkVersion har ≥ 1 Delareal. Når en mark oprettes eller importeres, oprettes automatisk ét delareal, der dækker hele marken.
Afgrødevalg, aktiviteter og høst peger på delarealer. Kode, der regner på "en mark", summerer dens delarealer.
**AC:**
- [ ] En ny mark på 10,00 ha får automatisk ét delareal på 10,00 ha.
- [ ] Summen af delarealernes areal er altid lig markens areal (±0,01 ha). En opdeling, der efterlader huller eller overlap > 0,01 ha, afvises.
- [ ] Når markens ydre grænse rettes, og den har ét delareal, følger delarealet med. Har den flere, beskæres delarealerne til den nye grænse, og brugeren får en advarsel.

### T1.8 Opdel en mark i parallelle striber (M)
**Løsning:** Brugeren vælger en retning (tegner en linje på kortet eller vælger en af markens kanter, senere en AB-linje fra AgOpenGPS)
og angiver striberne som en liste af bredder i meter, fx `12, 12, 24, rest`. Geometrien beregnes i backend (Shapely, i EPSG:25832).
Forhåndsvisning på kortet før der gemmes.
**AC:**
- [ ] En rektangulær mark på 100 × 300 m, opdelt langs den lange side med bredderne `20, 30, rest`, giver 3 delarealer på 0,60, 0,90 og 1,50 ha.
- [ ] Striberne overlapper ikke, og deres union er lig marken (test med `symmetric_difference` < 1 m²).
- [ ] Stribernes kanter er parallelle med den valgte retning (vinkelafvigelse < 0,1°).
- [ ] En skæv (ikke-rektangulær) mark kan også opdeles. Striber, der falder uden for marken, fjernes, og den sidste stribe får resten.
- [ ] Bredder, der summer til mere end markens bredde uden `rest`, giver en fejl, der siger hvor meget der mangler.
- [ ] Forhåndsvisningen gemmer intet (test: antallet af delarealer er uændret, før der trykkes "Gem").

### T1.9 Opdel med en tegnet linje og flet delarealer (S)
**AC:**
- [ ] En linje tegnet tværs over et delareal deler det i to. En linje, der ikke krydser delarealet helt, afvises.
- [ ] To nabodelarealer kan flettes til ét. Ikke-nabodelarealer kan ikke flettes.
- [ ] Et delareal, der har registrerede aktiviteter eller høst, kan ikke deles eller flettes. Brugeren får besked om at oprette en ny opdeling for næste år i stedet.

### T1.10 Navngiv og vis striber (S)
**AC:**
- [ ] Delarealer får automatiske navne (`3a`, `3b` … for mark 3), som kan omdøbes.
- [ ] Kortet viser delarealerne med afgrødens farve og navn. Markliste og sædskiftematrix viser en række pr. delareal, grupperet under marken.

### T1.11 Opdeling følger med til næste år (S)
**AC:**
- [ ] "Opret nyt år" (T1.5) kan vælge "behold opdeling" eller "hele marken som ét delareal". Standard er "behold opdeling".
- [ ] Ændringer i opdelingen i det nye år påvirker ikke det gamle år.

---

## E2 – Sædskifte

### T2.1 Afgrøde pr. delareal pr. år (S)
**AC:**
- [ ] Man kan sætte hovedafgrøde, sort, efterafgrøde og flaget "økologisk" for Mark A i 2027.
- [ ] Et nyt valg af hovedafgrøde for samme mark og år erstatter det gamle (højst én række pr. mark og år).
- [ ] Ændringen kan ses i auditloggen.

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

### T3.1 CRUD for input (S)
**AC:**
- [ ] Man kan oprette frø, gødning (med N/P/K %), plantebeskyttelsesmiddel (krav: reg.nr) og andet.
- [ ] Et plantebeskyttelsesmiddel uden reg.nr afvises med 422.
- [ ] Et input, der er brugt i en aktivitet, kan ikke slettes. Det kan kun arkiveres, så det ikke vises i nye valg, men stadig vises i historikken.

### T3.2 Husdyrgødning og andre organiske gødninger (S)
**AC:**
- [ ] Man kan angive total-N og udnyttelsesprocent (fx kvæggylle) som felter.
- [ ] Udnyttet N pr. ha beregnes som `maengde × total_N × udnyttelse / areal` og vises med 1 decimal.

---

## E4 – Aktiviteter (kernen)

### T4.1 Registrer aktivitet på én mark (M)
**Løsning:** En mobilvenlig formular: type, mark, dato, areal (default: hele marken), maskine, input-linjer (dosis/ha **eller** total, den anden beregnes) og note.
**AC:**
- [ ] Sprøjtning på Mark A med 0,5 l/ha middel X på hele marken gemmes med en totalmængde på 5,0 l.
- [ ] Angiver man i stedet totalmængden 4,0 l på 8 ha, beregnes dosis til 0,5 l/ha.
- [ ] Et behandlet areal større end markens areal afvises med 422.
- [ ] Typen "sprøjtning" kræver mindst én input-linje med et plantebeskyttelsesmiddel. Uden den afvises den med 422.
- [ ] En dato i fremtiden giver en advarsel, ikke en fejl (det kan være en planlagt aktivitet, jf. T4.4).
- [ ] Formularen kan udfyldes og sendes på en 375 px skærm uden zoom (Playwright).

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

### T4.6 Detaljer for jordbearbejdning og såning (S)
Nødvendigt for senere at kunne sammenligne pløjning med reduceret jordbearbejdning, og for radrensning.
**AC:**
- [ ] Jordbearbejdning kræver redskab og kan have dybde (cm) og "vender jorden" (ja/nej). Pløjning er som standard "vender jorden = ja".
- [ ] Såning kan have udsædsmængde (kg/ha eller frø/m²), sort, parti/leverandør og rækkeafstand (cm). Rækkeafstanden gemmes også på afgrødevalget.
- [ ] Listen over aktiviteter kan filtreres på "vender jorden", så antallet af år siden sidste pløjning kan vises pr. delareal.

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
2. **M2 Marker og striber:** T1.1 → T1.2 → T1.7 → T1.6 → T1.4 → T1.8 → T1.10 → T2.1 → T1.9 → T1.5 → T1.11 → T2.2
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
- Marken skal **let kunne deles op i striber** med forskellige afgrøder (E1b).
- Auth skal være stærk fra start → kodeord + obligatorisk 2FA, sessioner der kan tilbagekaldes, CSRF og rate limiting (T0.4). Passkeys senere (T0.7).
