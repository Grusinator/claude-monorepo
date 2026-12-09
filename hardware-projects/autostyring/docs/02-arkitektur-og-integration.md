# 02 – Arkitektur: den anbefalede opsætning og vores

## Den anbefalede opsætning (AgOpenGPS standard)

- **Alt ligger på tabletten.** En mark ("field") er en mappe på tabletten. Grænsen køres ind med traktoren,
  eller den hentes fra KML eller ISO-XML. Spor (AB-linjer og kurver) laves i marken. Den kørte flade
  ("coverage") gemmes i mappen.
- **Ingen journal.** AgOpenGPS ved, hvor der er kørt, men ikke hvad der blev gjort, med hvilket middel eller
  hvor meget. Data kan deles via AgShare (en skytjeneste) eller som KML og ISO-XML.
- **RTK via mobilnet.** Tabletten kører NTRIP via en mobil hotspot til et betalt netværk eller RTK2go.
- **Én traktor, én tablet.** Redskaber og bredder sættes op i AgOpenGPS.

## Vores opsætning

markregister er stedet, hvor marker, planer og journal bor. Telefonen optager allerede GPS-spor (D10), og
datamodellen har plads til AgOpenGPS (`spor.kilde` = `aog_fil` eller `aog_live`; punkterne har `fix`,
`redskab_nede` og `sektioner`). Autostyringen skal passe ind i det.

| Emne | Anbefalet | Vores | Hvad det kræver |
|---|---|---|---|
| **Markgrænser** | Køres ind på traktoren eller hentes fra KML | markregister er stedet, hvor grænserne bor (fra Datafordeleren og egne rettelser). De sendes ud som **én KML pr. mark**. | Ny eksport i markregister: "Hent til AgOpenGPS" (KML i WGS84). AgOpenGPS kan selv lave en mark fra KML. |
| **Spor (AB-linjer)** | Laves i marken og glemmes, når marken slettes | Sporene skal **genbruges år efter år** og passe til striberne (striber.py) og til senere RTK-såning og radrensning. | Import af `TrackLines.txt` i markregister, og senere eksport tilbage. Første version: gem filen ved marken. |
| **Udført kørsel** | Gemmes i `Sections.txt` i markens mappe og samles over alle kørsler | Hver kørsel skal være én linje i journalen med dato, arbejde, mark og flade (`flade_kilde = spor`). | Import af `Sections.txt` (eller `Field.kml`). Filen skrives kun i forlængelse, så importen husker, hvor langt den nåede sidst, og tager kun de nye flader. **Filen har ingen tidspunkter**, så datoen kommer fra planen eller sættes ved importen. |
| **Tid og sensorer** | Ikke gemt | Ønsket: tid, fix, redskab nede, sektioner (som telefonsporene) | Fase 2: en lille logger på tabletten, der lytter på AgIO's UDP-data og gemmer punkter som `aog_live`. Ikke en del af første byg. |
| **Data hjem** | AgShare (sky) eller USB | **Ingen sky.** Gårdens data forlader ikke gården. Tabletten afleverer filer, når den er på gårdens wifi. | Upload af en zip af markmappen i browseren på tabletten (markregister kører kun på det lokale net). AgShare slås fra. |
| **Bredder** | Sættes i AgOpenGPS | `Redskab.arbejdsbredde_m` i markregister (fx spreder 15 m) | Samme tal begge steder. Importen advarer, hvis bredden i filen ikke passer til maskinen. |
| **RTK** | Betalt netværk eller RTK2go | **Én fælles base for gården** på FlockFence-masten (se nedenfor). Et GPSnet-abonnement er reserven. | Basestation (BOM pos. 24–27). Tabletten skal have mobildata i marken via telefonens hotspot. |
| **Traktorer uden kit** | – | Telefonens GPS-spor (D10) bruges stadig til de andre maskiner | Ingen ændring. |

## Fælles RTK-base med FlockFence

`hardware-projects/sheep-virtual-fence` (FlockFence) har allerede en plan for en egen base
([docs/12, option B](../../sheep-virtual-fence/docs/12-rtk-extension.md)): en ZED-F9P med antenne på ladens
mast, som kører `str2str` (RTKLIB) på FlockFence-Pi'en som NTRIP-caster. Den plan siger selv, at
korrektionerne kan deles med GPS-styring på traktorer. Der skal derfor kun være **én base på gården**:

- **Samme mast, Pi og PoE-kabel** som FlockFence' LoRa-base ([docs/06](../../sheep-virtual-fence/docs/06-assembly-base-station.md)).
  Pi og PoE-switch har du allerede. F9P'en sættes i Pi'ens USB.
- Hold GNSS-antennen ca. 1 m fra 868 MHz-antennen og over den, så LoRa-senderen ikke forstyrrer (en forsigtighed,
  ikke målt).
- Én `str2str` sender korrektionerne to steder hen:
  1. **Lokal caster på Pi'en** (`ntripc://:2101/FARM`). Den bruges af FlockFence' opmålingsstang og af
     tabletten, når den er på gårdens net.
  2. **Ud i marken.** Tabletten kører på mobilnet og kan ikke nå gårdens lokale net. Der er tre muligheder:
     - **RTK2go** (gratis): Basens position bliver offentligt synlig i RTK2go's liste, altså gårdens placering.
       Det er et privatlivsvalg, som du skal tage.
     - **Tailscale** på tablet og Pi: Ingen offentlig position, men Tailscale er udskudt indtil videre.
     - **GPSnet-abonnement**: Ingen egen base nødvendig i marken.
- **Opmåling går begge veje:** Traktoren med RTK kan køre en markgrænse eller et hegn op. AgOpenGPS gemmer
  den i `Field.kml`, og FlockFence kan importere KML som hegn ([docs/09](../../sheep-virtual-fence/docs/09-boundary-setup.md)).
  Projekterne deler kun filer, ikke kode.

## Filformater, vi skal kunne læse

Læst i AgOpenGPS' kildekode (`SourceCode/GPS/IO/`, develop-grenen, december 2026). Det er ikke en officiel
specifikation, så importen skal testes på rigtige filer fra tabletten.

- **Mappe:** `<Fields>/<marknavn>/` med `Field.txt`, `Boundary.txt`, `Sections.txt`, `TrackLines.txt`,
  `Headland.txt`, `Flags.txt`, `Contour.txt`, `RecPath.txt` m.fl. samt `Field.kml` og en ISO-XML-eksport.
- **Koordinater:** Lokale meter (øst, nord) i forhold til markens nulpunkt, som er linjen efter `StartFix` i
  `Field.txt` (bredde, længde). Hvilken projektion AgOpenGPS bruger, er ikke afklaret. **`Field.kml`
  indeholder grænser, spor og flader i WGS84** og er derfor den sikre vej ind i første version.
- **`Boundary.txt`:** `$Boundary`, derefter pr. ring: `True/False` (kør-igennem), antal punkter og ét punkt pr. linje
  `øst,nord,retning`.
- **`Sections.txt`:** Ingen overskrift. Pr. flade: et antal og derefter punkterne i en trekantstribe. Det første
  punkt ser ud til at være en farve. Filen skrives i forlængelse.
- **`TrackLines.txt`:** `$TrackLines`, derefter pr. spor: navn, retning, A, B, forskydning, type, synlig, antal
  kurvepunkter og punkterne.

## Konsekvenser for markregister (senere opgave, kræver brief)

Det her er **ikke** bygget. Det er en skitse til en fremtidig feature, som skal have en brief i
`apps/farm-suite/markregister/tasks.md` efter repoets regler:

1. Eksport: KML pr. mark (eller en zip med alle marker), klar til "Fra KML" i AgOpenGPS.
2. Import: zip af en markmappe → spor (`kilde = aog_fil`), flade til en planlagt eller ny kørsel, og
   gemte AB-linjer.
3. Senere: en logger til live-data (`aog_live`) og eksport af gemte AB-linjer tilbage til tabletten.
