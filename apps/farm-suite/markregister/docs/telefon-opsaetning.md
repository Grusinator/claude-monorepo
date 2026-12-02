# Sæt en telefon op til markregistret (testfasen på wifi)

Markregistret kører på pc'en og bruger sit eget certifikat. Hver telefon skal én gang have at vide,
at den skal stole på det. Det tager et par minutter. Adressen herunder er pc'ens adresse på wifi'et
(`MARKREGISTER_LAN_HOST` i `.env`), i dag `192.168.32.8`.

## 1. Hent certifikatet
Forbind telefonen til gårdens wifi, og åbn **http://192.168.32.8/markregister-ca.crt** (med `http`, ikke `https`).

## 2a. iPhone
1. Tryk **Tillad** for at hente profilen.
2. **Indstillinger → Profil hentet → Installer** (skriv telefonens kode).
3. **Indstillinger → Generelt → Om → Indstillinger for certifikattillid** → slå **Markregister lokal CA** til.

## 2b. Android
1. **Indstillinger → Sikkerhed og privatliv → Flere sikkerhedsindstillinger → Kryptering og loginoplysninger
   → Installer et certifikat → CA-certifikat** (navnene varierer lidt mellem mærker).
2. Vælg den hentede fil `markregister-ca.crt` og bekræft.

## 3. Åbn appen og læg den på hjemmeskærmen
1. Åbn **https://192.168.32.8**. Der må ikke komme en certifikatadvarsel. Gør der det, er trin 2 ikke færdigt.
2. Log ind med e-mail, kodeord og koden fra authenticator-appen.
3. Læg appen på hjemmeskærmen: iPhone (Safari): **Del → Føj til hjemmeskærm**. Android (Chrome): **⋮ → Installer app**.

## Hvis telefonen ikke kan nå pc'en
- Pc'en skal være tændt, og Docker skal køre.
- Pc'ens IP-adresse skal være fast. Reservér den i routeren (DHCP-reservation), ellers kan den skifte.
- Windows' firewall skal tillade indgående forbindelser til Docker på port 80 og 443 (privat netværk).
- En VPN på pc'en (fx NordVPN) kan skjule pc'en for det lokale net. Slå "synlig på LAN" til i VPN'ens indstillinger.

## Når appen senere får et rigtigt domæne
Med et domæne (fx `mark.wsh-it.dk`) og et certifikat fra Let's Encrypt skal telefonerne ikke sættes op. Så kan
certifikatet fra trin 2 slettes igen.
