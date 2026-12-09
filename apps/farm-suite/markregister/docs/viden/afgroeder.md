# Vidensbank: afgrøderne i planlægningen (P10)

Status: første udkast fra natten 9.–10. december 2026. Hver afgrøde har korte noter om dyrkningen, som skabelonerne i
`skabeloner.py` bygger på. Noter **uden kilde** er Claudes almindelige viden om dansk praksis og er **ikke tjekket**.
Kurver og priser står i `afgroedeprofiler.py` og er antagelser. Ret gerne her, når I ved bedre.

## Generelle kilder

- Landbrugsstyrelsen: [Økologivejledning 2024](https://lbst.dk/media/25991/OEkologivejledning_2024_ver.1.3.pdf):
  reglerne for økologisk planteproduktion, ikke dyrkningsråd pr. afgrøde.
- SEGES/Organic Eprints: [Kom godt i gang med økologisk planteproduktion](https://orgprints.org/id/eprint/54766/1/kom-godt-i-gang-med-oekologisk-planteproduktion-jabp-web_side-6-9.pdf).
- Landbrugsavisen: [Valg af vårafgrøder til økologiske marker](https://landbrugsavisen.dk/valg-af-vaarafgroeder-til-oekologiske-marker-39601).
  Havre klarer sig bedst økologisk blandt vårkornet. Hestebønner er de mest dyrkningssikre bælgsæd, hvis lusene holdes nede.
- Normudvalget/DCA: kvælstofnormerne bygger på flerårige forsøg; se `data/kvaelstofnormer_2026_27.csv`.

## Korn

- **Vinterhvede**:
  - Sås 15/9–10/10 efter pløjning, eller med regenerativ skabelon direkte i stub med kløverudlæg.
  - Økologisk: strigling forår, husdyrgødning marts–april.
  - Kræver god forfrugt (kløvergræs, bælgsæd). (ikke tjekket)
- **Vårhvede, vårspelt**: sås tidligt (20/3–15/4) og høstes senere end vårbyg. Kræver mere kvælstof for proteinet. (ikke tjekket)
- **Vinterrug**:
  - Den mest nøjsomme vinterafgrøde, god på sandjord.
  - Høstes tidligt (sidst i juli).
  - Kraftigt rodnet konkurrerer godt mod ukrudt.
  
  (ikke tjekket)
- **Vårrug**: sjælden; som vinterrug, men lavere udbytte. (ikke tjekket)
- **Vinterbyg**: sås først (10–30/9), høstes først (midt juli). Følsom for udvintring og virus ved tidlig såning. (ikke tjekket)
- **Vårbyg**: den mest almindelige økologiske afgrøde. Sås 25/3–20/4, blindstrigling og strigling i maj. (ikke tjekket)
- **Havre**:
  - Klarer sig bedst økologisk.
  - Nøjsom og konkurrencestærk.
  - Foderprisen er lavere; afskallet havre til konsum giver mere. (kilde: Landbrugsavisen ovenfor)
- **Triticale**: som vinterhvede, men mere nøjsom. Mest til foder. (ikke tjekket)
- **Vinterspelt**: sås lidt senere end hvede og tåler lavere N. Afskalning kræves før salg. (ikke tjekket)

## Bælgsæd (ingen kvælstof)

- **Hestebønner**:
  - Trives bedst på lerjord eller vandet sandjord.
  - Meget tørkefølsom.
  - Undgå ærter og hestebønner i de foregående fem år på grund af sygdomme.
  
  Kilde: Teknologisk Institut, [Dyrkningsvejledning for bælgsæd til økologiske fjerkræ](https://www.dti.dk/_/media/89651%5FDyrkningsvejledning%20for%20b%E6lgs%E6d%20til%20%F8kologiske%20fjerkr%E6.pdf).
- **Ærter**: sås tidligt og høstes sidst i juli/august. Lejesæd gør høsten svær. Sædskiftepause 5 år. (ikke tjekket)
- **Lupin**: kræver sur til neutral, let jord og tåler ikke kalk. Høstes sent. (ikke tjekket)
- **Linser**:
  - Sås gerne med havre eller byg som støtteafgrøde, fordi planten er lav og lægger sig.
  - Varme- og tørkeelskende.
  - Nicheafgrøde.
  
  (ikke tjekket)

## Olie- og specialafgrøder

- **Vinterraps**:
  - Sås 10–25/8.
  - Økologisk på rækkeafstand med radrensning efterår og forår.
  - Kræver meget kvælstof om foråret; glimmerbøsser er den store risiko økologisk.
  - Sædskiftepause 4 år.
  
  (ikke tjekket)
- **Oliehør**: sås i april og striglet forsigtigt. Høstes sent i august/september; stænglerne er seje for mejetærskeren. (ikke tjekket)
- **Solsikke**: kræver varm jord ved såning (20/4–10/5) og rækkeafstand til radrensning. Høstes september/oktober med høj vandprocent. (ikke tjekket)
- **Hamp (industrihamp)**:
  - **Kræver tilladelse fra Landbrugsstyrelsen** hvert år.
  - Kun certificeret udsæd af godkendte sorter med højst 0,2 % THC giver grundbetaling.
  - Sås tæt i maj og skygger selv ukrudtet væk.
  
  Kilde: [Vejledning om tilladelse til at dyrke industrihamp 2026](https://lbst.dk/Media/639057127968994556/Vejledning%20til%20ans%C3%B8gning%20om%20tilladelse%20til%20at%20dyrke%20industrihamp%202026.pdf).
- **Boghvede**:
  - Frostfølsom: sås sidst i maj/først i juni.
  - Kort vækstsæson, ingen eller lidt gødning.
  - God til at undertrykke ukrudt og god for bestøvere.
  
  (ikke tjekket)
- **Quinoa**:
  - Dyrkes mest på Lolland-Falster og Fyn.
  - En økologisk avler på Lolland har høstet 700–1.200 kg rensede frø pr. ha.
  - Ukrudtsbekæmpelsen er afgørende.
  
  Kilder: Landbrugsavisen, [Quinoa har potentiale til højt udbytte, hvis ukrudt holdes i skak](https://landbrugsavisen.dk/mark/quinoa-har-potentiale-til-h%C3%B8jt-udbytte-hvis-ukrudt-holdes-i-skak); NORSØK, [Quinoa – dyrking](https://orgprints.org/id/eprint/31179/1/Quinoa%20NORS%C3%98K%20Faginfo%202%202017%20Susanne%20Friis%20Pedersen.pdf) (norsk, ikke læst igennem).
- **Kommen**:
  - Toårig: udlægges i en dæksæd det første år og høstes i juli det andet år.
  - Ukrudt er den store udfordring økologisk.
  - Skabelonen gælder høståret.
  
  (ikke tjekket)

## Grovfoder, brak og flerårige

- **Majs (helsæd)**: sås 22/4–12/5, når jorden er 8–10 °C. Økologisk med blindstrigling og radrensning 2 gange. Høstes i oktober. (ikke tjekket)
- **Kløvergræs (slæt)**: 3 slæt økologisk og 4 konventionelt med gødning. Den bedste forfrugt for korn. (ikke tjekket)
- **Brak**: slås én gang om året (august, eller i marts). Tjek de gældende regler for brak og slåningsperioder hvert år. (ikke tjekket)
- **Pil (energipil)**:
  - Plantes om foråret som 20 cm stiklinger i dobbeltrækker, ca. 12.000 pr. ha.
  - Høstes hvert 2.–3. år om vinteren.
  - Kilde: Aarhus Universitet, [Energipil: dyrkning (plakat)](https://dca.au.dk/fileadmin/DJF/Arrangementer/poster_Energipil_dyrkning.pdf);
    Energistyrelsen, [Pilerapport (2024)](https://ens.dk/sites/default/files/media/documents/2024-11/pilerapport.pdf).

## Mangler

- SEGES' dyrkningsvejledninger pr. afgrøde (landbrugsinfo.dk) kræver ofte login; jeg har ikke læst dem.
- Kvælstofkurver fra Landsforsøgene pr. afgrøde: de bør tastes ind på siden Kvælstofkurver, når I har dem.
