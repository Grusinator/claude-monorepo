"""The crops we plan with (P10): organic and conventional, common and a few odd ones.

Each profile has the crop codes it covers, whether it is perennial (a perennial field is locked for
the optimiser by default), an assumed nitrogen response and an assumed sales price for organic and
conventional farming. The figures are **assumptions**: round, realistic numbers for a middle field
(JB 4-6, average year), meant to get the plan working until better ones are known. A farm's own
price (V17) and Danmarks Statistik's prices come first; the yield model (V12) comes first for the
crops it knows, and the curve then only gives the shape (how the yield changes with N).

The response is a quadratic curve with a plateau: it rises like a parabola until `n_plateau`
and is flat after it. A plain parabola is known to put the economic optimum too high, because it
falls again after its top; the plateau avoids that. Yields are t/ha (dry matter for whole-crop
maize, clover grass and willow).
"""

import math
from dataclasses import dataclass, field
from decimal import Decimal

MODELS = {
    "kvadratisk_plateau": "Kvadratisk med plateau",
    "mitscherlich": "Mitscherlich (eksponentiel)",
    "parabel": "Parabel (ren andengrad)",
}


@dataclass(frozen=True)
class Kurve:
    """Yield (t/ha) against N (kg/ha). For the quadratic models `n_plateau` is where the curve
    tops (flat after it with a plateau, falling again for a plain parabola); for Mitscherlich it is
    the rate constant k (kg N): ymax - (ymax - y0) x e^(-N/k)."""

    y0: float  # t/ha without N
    ymax: float  # t/ha at the top (Mitscherlich: the asymptote)
    n_plateau: float = 0  # kg N/ha; 0 = no response
    model: str = "kvadratisk_plateau"

    def udbytte(self, n: float) -> float:
        n = max(0.0, float(n))
        if self.n_plateau <= 0:
            return self.y0 if self.ymax == self.y0 else self.ymax
        gain = self.ymax - self.y0
        if self.model == "mitscherlich":
            return self.ymax - gain * math.exp(-n / self.n_plateau)
        x = n / self.n_plateau
        if self.model == "kvadratisk_plateau" and x >= 1:
            return self.ymax
        return self.y0 + gain * (2 * x - x * x)

    def marginal(self, n: float) -> float:
        """t per kg N at n."""
        if self.n_plateau <= 0:
            return 0.0
        gain = self.ymax - self.y0
        if self.model == "mitscherlich":
            return gain / self.n_plateau * math.exp(-n / self.n_plateau)
        if self.model == "kvadratisk_plateau" and n >= self.n_plateau:
            return 0.0
        return 2 * gain / self.n_plateau * (1 - n / self.n_plateau)

    def optimum(self, pris_kr_t, n_kr_kg) -> int:
        """The kg N/ha where one more kg N earns just what it costs (0 without a response)."""
        gain = self.ymax - self.y0
        if self.n_plateau <= 0 or gain <= 0 or not pris_kr_t:
            return 0
        ratio = float(n_kr_kg) / float(pris_kr_t)  # t crop per kg N
        if self.model == "mitscherlich":
            q = gain / (self.n_plateau * ratio) if ratio > 0 else math.inf
            n = self.n_plateau * math.log(q) if q > 1 else 0.0
            return int(round(min(n, 600.0)))
        n = self.n_plateau * (1 - ratio * self.n_plateau / (2 * gain))
        return int(round(min(max(n, 0.0), self.n_plateau)))


@dataclass(frozen=True)
class Profil:
    key: str
    navn: str
    koder: tuple[int, ...]  # SGAV crop codes; the first is the one we plan with
    oeko: Kurve
    konv: Kurve
    pris: dict = field(default_factory=dict)  # "oeko"/"konv" -> kr per t (antaget)
    flerarig: bool = False
    note: str = ""

    def kurve(self, form: str) -> Kurve:
        return self.oeko if form == "oeko" else self.konv


def _p(key, navn, koder, konv, oeko, pris_konv, pris_oeko, flerarig=False, note=""):
    return key, Profil(
        key, navn, tuple(koder), Kurve(*oeko), Kurve(*konv),
        {"konv": Decimal(pris_konv), "oeko": Decimal(pris_oeko)}, flerarig, note,
    )  # fmt: skip


# konv / oeko curves: (y0, ymax, n_plateau); prices kr/t (Dec 2026, rounded; assumed)
PROFILES: dict[str, Profil] = dict([
    _p("vinterhvede", "Vinterhvede", (11, 13), (4.5, 9.5, 230), (3.0, 6.0, 160), 1650, 3300),
    _p("vaarhvede", "Vårhvede", (2, 6), (3.5, 7.0, 170), (2.5, 4.8, 120), 1650, 3300),
    _p("vinterrug", "Vinterrug", (14,), (4.0, 8.5, 190), (2.8, 5.5, 130), 1450, 2800),
    _p("vaarrug", "Vårrug", (55,), (2.8, 5.5, 130), (2.0, 4.0, 100), 1450, 2800),
    _p("vinterbyg", "Vinterbyg", (10,), (4.0, 8.0, 200), (2.8, 5.2, 140), 1450, 2700),
    _p("vaarbyg", "Vårbyg", (1,), (3.2, 6.5, 150), (2.3, 4.3, 110), 1500, 2800),
    _p("havre", "Havre", (3, 57), (3.0, 6.0, 130), (2.2, 4.2, 100), 1400, 2700),
    _p("triticale", "Triticale", (16, 56), (4.0, 8.0, 190), (2.8, 5.3, 130), 1400, 2600),
    _p("vinterspelt", "Vinterspelt", (9,), (2.5, 5.5, 140), (2.0, 3.8, 110), 2600, 4800),
    _p("vaarspelt", "Vårspelt", (8,), (2.0, 4.5, 110), (1.6, 3.2, 90), 2600, 4800),
    _p("hestebonner", "Hestebønner", (31,), (4.5, 4.5), (3.5, 3.5), 2000, 4200,
       note="Bælgplante: binder selv kvælstof."),
    _p("aerter", "Ærter", (30,), (4.0, 4.0), (3.0, 3.0), 2100, 4300,
       note="Bælgplante: binder selv kvælstof."),
    _p("lupin", "Lupin", (32,), (3.0, 3.0), (2.3, 2.3), 2200, 4500,
       note="Bælgplante; kræver sur, let jord."),
    _p("linser", "Linser", (26,), (1.5, 1.5), (1.0, 1.0), 8000, 14000,
       note="Bælgplante; ofte med en støtteafgrøde (havre)."),
    _p("vinterraps", "Vinterraps", (22,), (1.5, 4.5, 200), (1.0, 2.5, 150), 3500, 7500),
    _p("oliehoer", "Oliehør", (40,), (0.8, 2.0, 80), (0.6, 1.4, 60), 4500, 9000),
    _p("solsikke", "Solsikke", (24,), (1.0, 2.5, 80), (0.8, 1.8, 60), 4000, 8500),
    _p("hamp", "Hamp", (42,), (0.6, 1.4, 100), (0.4, 1.0, 80), 6000, 12000, note="Frø."),
    _p("boghvede", "Boghvede", (53,), (1.0, 1.8, 40), (0.8, 1.4, 30), 4000, 8000,
       note="Nøjsom; for meget N giver lejesæd."),
    _p("quinoa", "Quinoa", (52,), (1.0, 2.2, 90), (0.7, 1.5, 70), 7000, 14000),
    _p("kommen", "Kommen", (122,), (0.6, 1.5, 100), (0.4, 1.0, 80), 12000, 20000, True,
       "Toårig: høstes året efter udlæg."),
    _p("majshelsaed", "Majshelsæd", (216, 218), (9.0, 15.0, 170), (7.0, 11.0, 130), 1600, 2000,
       note="t tørstof/ha og kr/t tørstof."),
    _p("kloevergraes", "Kløvergræs", (261, 260, 285, 174), (7.0, 10.0, 120), (7.0, 9.5, 80),
       1500, 1800, True, "Slæt; t tørstof/ha. Kløveren binder kvælstof."),
    _p("brak", "Brak", (310, 345), (0, 0), (0, 0), 0, 0,
       note="Slås én gang om året (august eller forår)."),
    _p("pil", "Pil", (592,), (9.0, 9.0), (8.0, 8.0), 450, 450, True,
       "Energipil; høstes hvert 2.-3. år, t tørstof/ha/år."),
])  # fmt: skip

BY_CODE: dict[int, Profil] = {k: p for p in PROFILES.values() for k in p.koder}


def for_code(kode: int | None) -> Profil | None:
    return BY_CODE.get(kode) if kode is not None else None


def is_perennial(kode: int | None) -> bool:
    p = for_code(kode)
    return bool(p and p.flerarig)


def assumed_price(kode: int | None, form: str) -> Decimal | None:
    p = for_code(kode)
    if p is None or not p.pris.get(form):
        return None
    return p.pris[form]
