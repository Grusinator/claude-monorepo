# Status fra natten 4.–5. december 2026

Arbejdet kører opgaverne i `tasks.md` igennem i prioriteret rækkefølge (M9, M10, M11). Hver opgave committes for sig;
migrationer deployes efter backup. Denne fil opdateres undervejs.

## Færdigt
- **U2** Forsiden og login går direkte til Marker. Menusiden er slettet.
- **U3** Kort-fanen er væk. Tegn ny mark, ret grænse, del og flet ligger under Marker → "Tegn og ret marker" (`/kort` sender videre).
- **U5** Markår vælges i topbjælken (og mobilmenuen) og huskes; sidernes egne vælgere er fjernet. `?aar=` i adressen vinder.

## Sprunget over / venter
- **V1, V2, V10** (afgrødehistorik, jordbund, udledningsgrænser) venter: SGAV's server svarer ikke (først vedligeholdelse, så timeout).
- **Screenshots** tages ikke i nat: PC'en har for lidt hukommelse til en browser (se Problemer). Siderne er testet med pytest.

## Spørgsmål til PO

## Problemer
- PC'ens hukommelse: Docker/WSL holder ~14 GB, og der er ingen sidefil. Det fik Claude til at gå ned i aftes. Forslag:
  `%UserProfile%\.wslconfig` med `[wsl2]` og `memory=8GB`, genstart Docker Desktop (eller slå en sidefil til).
