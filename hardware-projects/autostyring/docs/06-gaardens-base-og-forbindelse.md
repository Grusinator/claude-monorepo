# 06 – Samlet løsning: gårdens base og forbindelsen ud i marken

Intet er sat op endnu (december 2026). Derfor bygges **én fælles base** fra starten. Den betjener både
autostyringen og FlockFence (hegnsradio og RTK-opmåling).

```
                 ladens mast (PoE fra gårdens switch)
   ┌───────────────────────────────────────────────────────────────┐
   │ GNSS-antenne (multiband)      ◄─ ca. 1 m over ─►  868 MHz-antenne│
   │        │                                              │          │
   │ IP65-boks: simpleRTK2B (ZED-F9P) ─USB─ Raspberry Pi ─USB─ RAK4631│
   │            "base"                     │ str2str: NTRIP-caster   │
   │                                       │ :2101/FARM (kodeord)    │
   │                                       │ FlockFence-server       │
   └───────────────────────────────────────┼─────────────────────────┘
                                           │ Ethernet/PoE
                            gårdens router + VPN-server (senere)
                                           │
               internettet ─── mobilnet ─── telefonens hotspot
                                           │
                    tablet i traktoren: VPN-klient → AgIO NTRIP → caster på Pi'en
```

## Hvorfor sådan

- **Én antenne, én modtager, én Pi.** Den sparer en ekstra Pi og mast i forhold til to separate projekter.
- **Ingen offentlig base.** Korrektionerne går kun gennem gårdens egen VPN. Gårdens position kommer ikke på
  RTK2go's offentlige liste.
- **Telefonens hotspot** giver tabletten internet i marken. Korrektionerne fylder ca. 0,5–1 KB/s, altså ca. 2–4 MB
  i timen. Det er småt på et almindeligt mobilabonnement.
- **Samme VPN kan bruges til markregister.** Når VPN'en er oppe, kan telefonen også sende noter og GPS-spor
  fra marken, uden at vente på gårdens wifi.

## Forbindelsen: tre trin

| Trin | Hvad | Hvornår kan traktoren få RTK? |
|---|---|---|
| **1. Nu** | Basen kører og sender til den lokale caster på Pi'en. | Kun hvor tabletten når gårdens wifi (gården og nære marker). Det er nok til bordtest, montering og den første prøvekørsel. |
| **2. VPN** (din opgave, når I åbner op) | WireGuard på routeren (hvis den kan) eller Tailscale på Pi og tablet. Tabletten kobler på VPN'en via telefonens hotspot og bruger casteren med Pi'ens VPN-adresse. | Alle marker inden for ca. 15 km. |
| **Reserve** | En måned GPSnet (forespørg pris), hvis VPN'en ikke er klar, når sæsonen starter. | Overalt med mobildækning. |

**Port-viderestilling** (port 2101 fra routeren direkte til Pi'en) virker også, men kodeordet sendes ukrypteret, og
Pi'en bliver synlig på internettet. VPN er derfor anbefalet. Viderestilling er kun en nødløsning.

## Basens position (vigtigt for at grænserne passer)

Basen skal kende sin egen position præcist. Alle RTK-positioner flytter sig med samme fejl som basen.

- **Survey-in** (modtageren gennemsnitter selv i 24 timer): Det er gratis, men kun præcist til ca. 0,5–2 m absolut.
  Autostyringen virker fint, for pass-til-pass er stadig 2 cm. Men markgrænser fra markregister og hegn
  ligger så en meter eller to skævt.
- **Bedre:** Mål basen ind én gang til få cm. Der er to måder:
  1. **En dags GPSnet** på en rover ved siden af antennen.
  2. **PPP-tjeneste:** Log 24 timers rådata og send filen til en gratis PPP-tjeneste (fx NRCan CSRS-PPP). Det
     sender gårdens position til en udenlandsk tjeneste, så det er et privatlivsvalg.

  Skriv derefter koordinaten fast i basens konfiguration (fixed mode).

## Opsætning af basen (kort)

Byg FlockFence-delen efter [FlockFence docs/06](../../sheep-virtual-fence/docs/06-assembly-base-station.md).
GNSS-delen lægges i samme boks:

1. **Pi:** Brug din Pi. Er det en Pi 4 eller 5, har den USB nok til både RAK4631 og simpleRTK2B. Er det en Zero 2 W,
   så skal der en lille USB-hub med (BOM pos. 28). Raspberry Pi OS Lite 64-bit.
2. **ZED-F9P som base:** I u-center: fixed mode med de indmålte koordinater (eller survey-in de første døgn).
   Send RTCM3 1005, 1074, 1084, 1094, 1124 og 1230 på USB. Slå NMEA fra på USB. Gem i flash.
3. **Caster:** Installér RTKLIB (`sudo apt install rtklib`) og kør som en systemd-tjeneste:
   ```
   str2str -in serial://ttyACM1:115200 -out ntripc://farm:<kodeord>@:2101/FARM
   ```
   (Porten `ttyACM1` afhænger af rækkefølgen; brug `/dev/serial/by-id/...` i tjenesten.) Kodeordet står kun i
   tjenestens miljøfil på Pi'en, aldrig i git.
4. **Antenne:** Multiband-antennen på et beslag ca. 1 m over 868 MHz-antennen, med fri himmel hele vejen rundt.
   Brug kort kabel ind i boksen.
5. **Test på gården:** Tabletten (eller en telefon med en NTRIP-app) på gårdens wifi → caster `<Pi-IP>:2101/FARM`.
   ☐ Roveren viser RTK fixed inden for et minut.

## Hvad det giver FlockFence

- **Hegn opmålt med traktoren:** Kør hegnslinjen med autostyring-kittet, eksportér `Field.kml` og importér det i
  FlockFence. Så er en separat opmålingsstang (FlockFence option A) ikke nødvendig.
- Halsbåndene bruger **ikke** RTK. Det er stadig rigtigt (strøm og radiobåndbredde, se FlockFence docs/12).
