# Autostyring: RTK-autostyring på den gamle traktor (AgOpenGPS)

> Et udkast til at bygge cm-præcis autostyring (RTK) på en ældre traktor med open source AgOpenGPS.
> Kørsel og markgrænser deles med markregister, så journalen fyldes uden at blive tastet ind igen.

**Status: kun et udkast til research, BOM og samlevejledning. Intet er købt eller bygget.** Traktormodel,
styringstype og ratstammens riller (splines) kendes ikke endnu, se de åbne spørgsmål i [TASKS.md](TASKS.md).

## Status

| Område | Stand |
|------|-------|
| Research | ☑ udkast ([docs/01-research.md](docs/01-research.md)) |
| Arkitektur og integration | ☑ udkast ([docs/02-arkitektur-og-integration.md](docs/02-arkitektur-og-integration.md)) |
| BOM | ☑ udkast ([docs/03-bom.md](docs/03-bom.md), [hardware/bom.csv](hardware/bom.csv)) |
| Samlevejledning | ☑ udkast ([docs/04-samlevejledning.md](docs/04-samlevejledning.md)) |
| Sikkerhed | ☑ udkast ([docs/05-sikkerhed.md](docs/05-sikkerhed.md)) |
| Fælles base og VPN | ☑ udkast ([docs/06-gaardens-base-og-forbindelse.md](docs/06-gaardens-base-og-forbindelse.md)) |
| Indkøbsliste | ☑ udkast ([hardware/orders/indkoeb-1.md](hardware/orders/indkoeb-1.md)) |
| Indkøb | ☐ |
| Prototype bygget | ☐ |
| Afprøvet i marken | ☐ |
| Import i markregister | ☐ (datamodellen er klar: `spor.kilde = aog_fil / aog_live`) |

## Arkitektur

```
  egen RTK-base (laderør)          traktor                                      hjemme
 ┌────────────────────────┐      ┌──────────────────────────────────────────┐   ┌──────────────────┐
 │ ZED-F9P + antenne      │ NTRIP│ antenne+jordplade på kabinetaget         │   │ markregister     │
 │ FlockFence-Pi: str2str │─────►│   │                                      │   │ (PostGIS)        │
 │ (eller GPSnet-abonnem.)│ via  │ AiO v4.5-boks: Teensy 4.1, ZED-F9P,      │   │                  │
 └────────────────────────┘ mobil│   BNO085 ─ Ampseal 23 ─┬ Keya-rattmotor  │   │ markgrænser KML ─┼──► tablet
                            hot- │                        ├ hjulvinkelsensor│   │                  │
                            spot │                        └ styre-/arbejds- │   │ ◄── Field.kml /  │
                                 │                          kontakt          │   │   Sections.txt   │
                                 │ Windows-tablet: AgIO + AgOpenGPS ◄─UDP──┘ │   │   (farm-wifi)    │
                                 └──────────────────────────────────────────┘   └──────────────────┘
```

RTK-basen deles med FlockFence (samme mast, Pi og PoE), se [docs/02](docs/02-arkitektur-og-integration.md#fælles-rtk-base-med-flockfence).
Tabletten styrer traktoren alene og kræver ingen forbindelse til markregister i marken. Markgrænserne går
ud til tabletten som KML, og den udførte kørsel kommer hjem som filer, når tabletten er på gårdens wifi.

## Hurtigt overblik

1. Svar på de åbne spørgsmål i [TASKS.md](TASKS.md): traktor, styring og ratstamme.
2. Bestil bølge A nu og bølge B efter traktormålene: [hardware/orders/indkoeb-1.md](hardware/orders/indkoeb-1.md). Det koster ca. **13.500 kr.** inkl. en brugt tablet og egen RTK-base (delt med FlockFence).
3. Saml og test på bordet, derefter i traktoren: [docs/04-samlevejledning.md](docs/04-samlevejledning.md).
4. Læs [docs/05-sikkerhed.md](docs/05-sikkerhed.md), før traktoren kører selv første gang.

## Mappeoversigt

Se `../README.md` for standardlayoutet. Projektet har ingen egen firmware eller server: boardet kører
AgOpenGPS' officielle firmware, og importen hører til i `apps/farm-suite/markregister`.
