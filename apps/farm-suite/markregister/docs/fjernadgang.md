# Adgang fra mobilen uden for wifi (Tailscale)

Tailscale er et privat VPN mellem dine egne enheder. Appen bliver ikke offentlig på internettet, og routeren skal ikke åbne porte
(et 5G-modem har typisk ingen offentlig IP-adresse).

## Sådan virker det uden åbne porte
Både PC og telefon forbinder *udad* til Tailscales koordinationsserver, som kun udveksler nøgler og adresser. Derefter laver de en
krypteret WireGuard-forbindelse direkte til hinanden ("NAT traversal": begge sender UDP-pakker udad samtidig, så routerne lukker dem ind).
Lykkes det ikke, går trafikken krypteret gennem Tailscales relæer (DERP). Tailscale kan ikke læse den. Til privat brug er det gratis
(op til 3 brugere og 100 enheder i dag).

**Uden et firma:** Headscale er en open source-udgave af koordinationsserveren, som man selv kan køre, men den skal stå et sted, telefonen
kan nå, fx en lille VPS til ca. 30-50 kr./md. Med fiber og en offentlig IP-adresse kan man i stedet køre WireGuard direkte på PC'en eller
routeren med én åben UDP-port. Det kan vi tage, når fiberen kommer.

## Opsætning (ved PC'en, ca. 5 minutter)
1. Installér på PC'en og tryk **Ja** til Windows-spørgsmålet:
   ```powershell
   winget install --id Tailscale.Tailscale -e
   ```
2. Log ind i Tailscale-vinduet, der åbner sig (Google, Microsoft eller GitHub).
3. Installér appen **Tailscale** på telefonen og log ind med samme konto.
4. I Tailscales admin-side (login.tailscale.com → DNS): slå **MagicDNS** og **HTTPS Certificates** til.
5. Sig til Claude. Så gøres resten:
   - `tailscale serve --bg http://127.0.0.1:8001`: appen kommer på `https://<pc-navn>.<tailnet>.ts.net` med et rigtigt certifikat
     (ingen CA på telefonen).
   - Navnet lægges i `MARKREGISTER_ALLOWED_HOSTS` i `.env`, og appen genstartes.

Telefonen kan så åbne adressen, når Tailscale-appen er tændt, både på wifi og mobildata.
