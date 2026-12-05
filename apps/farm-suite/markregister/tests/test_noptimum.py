"""Economic optimum N (V13): the norm moved by the farm's price ratio."""

from datetime import date
from decimal import Decimal as D

from sqlalchemy.orm import Session

from markregister import noptimum, priser
from tests.helpers import login
from tests.test_udbyttemodel import setup


def test_optimum_moves_with_the_price_ratio():
    # 12 kr/kg N, barley 1500 kr/t -> ratio 8; 2 above the norm's 6 -> 10 kg less
    o = noptimum.optimum(D(130), "korn", D(1500), D(12), 6, 5)
    assert o.prisforhold == 8 and o.kg_ha == 120 and o.afvigelse_kg_ha == -10
    assert o.tab_kr_ha == 15  # 0.1 x 10^2 kg x 1.50 kr
    assert "130 + 5 × (6 − 8.0)" in o.forklaring[1]
    cheap = noptimum.optimum(D(130), "korn", D(3000), D(6), 6, 5)  # ratio 2
    assert cheap.kg_ha == 150 and cheap.afvigelse_kg_ha == 20
    capped = noptimum.optimum(D(20), "korn", D(1000), D(30), 6, 5)  # ratio 30
    assert capped.kg_ha == 0 and "uden for forsøgenes" in capped.forklaring[-1]
    assert noptimum.optimum(D(130), "baelgsaed", D(1500), D(12), 6, 5) is None
    assert noptimum.optimum(D(130), "korn", None, D(12), 6, 5) is None
    assert noptimum.optimum(None, "korn", D(1500), D(12), 6, 5) is None


def test_optimum_on_the_nutrient_page(client, user, app_db):
    with Session(app_db) as db:
        setup(db)  # 4 ha spring barley in 2027
        priser.add_price(db, 1, date.today(), D(1500), "kontrakt", None, None, None, None)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/kvaelstof?saeson=2027").text
    assert "Økonomisk optimum" in page and "Prisforhold 8.0" in page
