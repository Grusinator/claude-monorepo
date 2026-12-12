"""P10 part 2: fitting a crop's nitrogen response to measured points (kg N, t/ha), with a choice of
model, and keeping the fitted curve as the farm's curve for the crop."""

from decimal import Decimal as D

import pytest
from sqlalchemy.orm import Session

from markregister import afgroedeprofiler as P
from markregister import kvaelstofkurver as K
from tests.helpers import csrf_from, login

NS = (0, 40, 80, 120, 160, 200, 240)


def points_of(curve, noise=()):
    noise = list(noise) or [0] * len(NS)
    return [(n, round(curve.udbytte(n) + e, 3)) for n, e in zip(NS, noise, strict=True)]


@pytest.mark.parametrize(
    "true",
    [
        P.Kurve(3.0, 6.0, 160, "kvadratisk_plateau"),
        P.Kurve(2.5, 7.0, 70, "mitscherlich"),
        P.Kurve(3.0, 6.5, 190, "parabel"),
    ],
)
def test_a_curve_is_found_again_from_its_own_points(true):
    fit = K.fit(points_of(true), true.model)
    assert fit.kurve.model == true.model and fit.r2 > 0.999
    assert fit.kurve.y0 == pytest.approx(true.y0, abs=0.05)
    assert fit.kurve.ymax == pytest.approx(true.ymax, abs=0.05)
    assert fit.kurve.n_plateau == pytest.approx(true.n_plateau, rel=0.05)


def test_a_plain_parabola_puts_the_optimum_higher_than_the_plateau_on_levelling_data():
    data = points_of(
        P.Kurve(3.0, 6.0, 140, "kvadratisk_plateau"), (0.1, -0.1, 0.05, 0, -0.05, 0.1, 0)
    )
    plateau, parabola = K.fit(data, "kvadratisk_plateau"), K.fit(data, "parabel")
    assert plateau.r2 > 0.98
    assert plateau.kurve.optimum(D(3300), D(12)) < parabola.kurve.optimum(D(3300), D(12))


def test_points_are_read_from_text_and_bad_ones_are_named():
    assert K.parse_points("0; 3,1\n60 4,5\n\n120\t5,2") == [(0, 3.1), (60, 4.5), (120, 5.2)]
    with pytest.raises(K.KurveError, match="linje 2"):
        K.parse_points("0;3\nhalvtreds;4")
    with pytest.raises(K.KurveError, match="mindst 3"):
        K.fit([(0, 3), (100, 5)], "kvadratisk_plateau")
    with pytest.raises(K.KurveError, match="forskellige"):
        K.fit([(100, 3), (100, 5), (100, 4)], "mitscherlich")
    with pytest.raises(K.KurveError, match="model"):
        K.fit([(0, 3), (50, 4), (100, 5)], "spline")


def test_the_farms_curve_replaces_the_assumed_one_until_reset(db):
    from markregister import marker

    marker.default_farm(db)
    wheat = P.PROFILES["vinterhvede"]
    assert K.curve_for(db, 11, "oeko") == wheat.oeko
    data = points_of(P.Kurve(3.2, 6.4, 150))
    fit = K.fit(data, "kvadratisk_plateau")
    K.save(db, "vinterhvede", "oeko", fit, data, "Egne striber 2026")
    db.flush()
    own = K.curve_for(db, 13, "oeko")  # every code of the profile
    assert own.ymax == pytest.approx(6.4, abs=0.05)
    assert K.saved(db, "vinterhvede", "oeko").note == "Egne striber 2026"
    assert K.curve_for(db, 11, "konv") == wheat.konv  # the other form keeps its own
    K.reset(db, "vinterhvede", "oeko")
    db.flush()
    assert K.curve_for(db, 11, "oeko") == wheat.oeko
    assert K.curve_for(db, 999999, "oeko") is None


def test_the_curve_page(client, user, app_db):
    login(client, user)
    page = client.get("/viden/kvaelstofkurver?afgroede=vinterhvede&form=oeko")
    assert page.status_code == 200 and "Kvælstofkurver" in page.text
    assert "<svg" in page.text and "Vinterhvede" in page.text and "antaget" in page.text
    text = "\n".join(f"{n};{str(y).replace('.', ',')}" for n, y in points_of(P.Kurve(3, 6, 150)))
    r = client.post("/viden/kvaelstofkurver", data={
        "csrf_token": csrf_from(page), "afgroede": "vinterhvede", "form": "oeko",
        "model": "kvadratisk_plateau", "punkter": text, "handling": "vis"})  # fmt: skip
    assert r.status_code == 200 and "R²" in r.text and "<circle" in r.text
    r = client.post("/viden/kvaelstofkurver", data={
        "csrf_token": csrf_from(page), "afgroede": "vinterhvede", "form": "oeko",
        "model": "kvadratisk_plateau", "punkter": text, "note": "test",
        "handling": "gem"}, follow_redirects=False)  # fmt: skip
    assert r.status_code == 303
    with Session(app_db) as db:
        assert K.curve_for(db, 11, "oeko").ymax == pytest.approx(6, abs=0.05)
    page = client.get("/viden/kvaelstofkurver?afgroede=vinterhvede&form=oeko")
    assert "egen kurve" in page.text and "Brug den antagne igen" in page.text
    r = client.post("/viden/kvaelstofkurver", data={
        "csrf_token": csrf_from(page), "afgroede": "vinterhvede", "form": "oeko",
        "model": "kvadratisk_plateau", "punkter": "0;3", "handling": "vis"})  # fmt: skip
    assert r.status_code == 422 and "mindst 3" in r.text
