# UI-session (rapid prototyping med UI MOCK)

Aftalt med PO 2026-12-13. Når PO beder om en "UI-session" (eller "UI mock", "skitse"), gælder dette.

## Hvad det er

- Knappen **UI MOCK** i appens topbjælke (og i mobilmenuen) fører til `/mock/`: skitser af skærmbilleder med
  opdigtede data. De ligner appen (samme `/static/app.css`, Leaflet og klasser), men er ikke koblet til databasen.
  Intet læses fra eller gemmes i den rigtige database; "Gem" viser kun en besked.
- Filerne ligger i `mock/` (uden for `src/`). Compose monterer mappen ind i containeren (`./mock:/app/mock:ro`), og
  `main.py` serverer den på `/mock`. En rettelse i `mock/` ses ved næste genindlæsning i browseren: ingen genbyg,
  ingen deploy.
- Opdigtede data står i `mock/data.js`: en tænkt bedrift (ikke den rigtige, ingen rigtige navne eller koordinater).
  `mock/shell.js` bygger topbjælke, faner, kortpanel, valg på kort og i tabel og "Gemt"-beskeden.
  Hver skitse er en `.html` med `data-gruppe`/`data-fane` på `<body>` og sit eget lille script.
- CSP gælder også her: ingen inline scripts eller `style="..."`; brug filer og klasser. Skitse-CSS står i `mock/mock.css`.

## Arbejdsgang i en UI-session

1. PO beskriver en ændring. Claude retter i `mock/` (og lægger en ny skitse til på `mock/index.html` under en
   dateret "Runde").
2. Ingen tests, ingen backup, ingen deploy, ingen intake-runde for skitserne. Claude tager gerne et skærmbillede
   (mobil og pc) for selv at tjekke, men det er ikke krævet.
3. PO kigger på `https://<LAN-IP>/mock/` (telefon) eller `https://localhost/mock/` og giver feedback. Gentag.
4. Når PO siger, at en skitse er godkendt ("implementér det", "byg det"), bliver den en almindelig feature efter
   repoets regler: brief i `tasks.md` (skitsen er en del af briefen), plan, tests, kode, backup, deploy.
   Skitsen bliver liggende i `mock/` som reference, til PO beder om at rydde op.
5. Mock-koden må aldrig importeres af appen eller kalde dens API'er, der skriver. Læsning af `/static/*` er fint.

## Status

- Runde 1 (2026-12-13): Sæsonplan og Markplan, som de ser ud efter P11. Udgangspunkt for feedback.
