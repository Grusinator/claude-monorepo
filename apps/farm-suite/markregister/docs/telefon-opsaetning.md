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
   På engelsk: **Settings → Security & privacy → More security settings → Encryption & credentials
   → Install a certificate → CA certificate**.
2. Vælg den hentede fil `markregister-ca.crt` og bekræft. Android advarer om, at netværket kan overvåges.
   Det er forventet, fordi det er jeres egen udsteder.
3. **Vælg typen "CA-certifikat" (CA certificate).** Typerne "Wi-Fi-certifikat" (Wi-Fi certificate) og
   "VPN- og appbrugercertifikat" (VPN & app user certificate) virker ikke til hjemmesider.
   Er det installeret som Wi-Fi-certifikat, så slet det under **Brugerloginoplysninger** og installér det igen.
4. Tjek: **Pålidelige loginoplysninger → fanen Bruger** (Trusted credentials → User) skal vise **Markregister lokal CA**.
5. Brug **Chrome**. Firefox på Android ignorerer som standard certifikater, man selv installerer. Skal det være Firefox:
   **Indstillinger → Om Firefox** → tryk 5 gange på logoet → **Hemmelige indstillinger → Use third party CA certificates**.

## 3. Åbn appen og læg den på hjemmeskærmen
1. Åbn **https://192.168.32.8**. Der må ikke komme en certifikatadvarsel (fx "Accept the risk"), og der skal være en lås
   i adresselinjen. Kommer der en advarsel, er trin 2 ikke færdigt. Tryk ikke bare "accepter": så virker hjemmeskærm-appen
   og offline-delen ikke.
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
