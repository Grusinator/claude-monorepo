"""Nitrogen norms (V9): gødskningsbekendtgørelsen 2026/27, Bilag 1, Tabel 1, and the N budget."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import afgroeder, goedning, inputs, kvaelstof, marker, plan, striber
from markregister.models import Dyrkningsomraade, MarkFakta
from tests.geofixtures import rect
from tests.helpers import login


def test_norms_as_in_the_regulation():
    """Rows checked against the PDF's text (BEK nr. 654 af 8. juli 2026)."""
    barley = [kvaelstof.norm(2027, 1, jb).norm_kg_ha for jb in (1, 2, 5, 7, 11)]
    assert barley == [136, 132, 140, 145, 97]
    assert kvaelstof.norm(2027, 1, 3, vandet=True).norm_kg_ha == 154
    wheat = [kvaelstof.norm(2027, 11, jb).norm_kg_ha for jb in (3, 4, 6, 8, 11)]
    assert wheat == [175, 180, 206, 218, 120]
    assert kvaelstof.norm(2027, 22, 1).norm_kg_ha == 159  # winter rape
    assert kvaelstof.norm(2027, 151, 1).norm_kg_ha == 186  # starch potatoes
    peas = kvaelstof.norm(2027, 30, 1)
    assert peas.norm_kg_ha == 0 and kvaelstof.table("2026_27")[30]["forfrugtsvaerdi"] == "18"


def test_the_preceding_crop_is_deducted_when_the_table_says_so():
    after_rape = kvaelstof.norm(2027, 11, 1, forfrugt=22)
    assert (after_rape.forfrugt_kg_ha, after_rape.kvote_kg_ha) == (18, 157)
    after_barley = kvaelstof.norm(2027, 11, 1, forfrugt=1)
    assert after_barley.kvote_kg_ha == 175  # barley leaves nothing
    assert "Jordtypen" in kvaelstof.norm(2027, 1, None).note
    assert kvaelstof.norm(2027, 999999, 1).note.startswith("Afgrøden har ingen norm")
    later = kvaelstof.norm(2029, 1, 1)
    assert later.periode == "2026_27" and not later.eksakt


def field_with_plan(db):
    afgroeder.import_file(db, None)
    v = marker.create_field(
        db, 2027, "1", "Mosen", rect(0, 0, 100, 400), confirm_overlap=True
    )  # 4 ha
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.set_crop(db, 2027, [area], striber.CropInput(1, None))  # spring barley
    db.add(
        MarkFakta(
            mark_version_id=v.id,
            dominerende_jb=1,
            jb_kilde="test",
            historik=[{"aar": 2026, "kode": 22, "afgroede": "Vinterraps", "pct": 100}],
        )
    )
    ns = inputs.create(db, inputs.parse_form("goedning", "NS 27-4", "kg", "", "27", "", ""))
    n, p, k, s = goedning.form_values("husdyrgoedning", "5", "", "", "")
    slurry = inputs.create(
        db, inputs.parse_form("husdyrgoedning", "Kvæggylle", "t", "", n, p, k, s, "70")
    )
    for item, dose in ((ns, Decimal(200)), (slurry, Decimal(20))):
        plan.plan_work(
            db,
            2027,
            [area],
            plan.PlannedWork("goedskning", date(2027, 4, 1), input_id=item.id, dosis_pr_ha=dose),
            None,
        )
    return v


def test_the_n_budget_of_a_field(db):
    field_with_plan(db)
    (row,) = kvaelstof.per_field(db, 2027)
    assert (row.jb, row.norm.norm_kg_ha, row.norm.forfrugt_kg_ha) == (1, 136, 18)
    assert row.kvote_kg == Decimal("472.0")  # (136 - 18) x 4 ha
    # 200 kg NS 27 = 54 kg N/ha; 20 t slurry at 5 kg N/t, 70 % = 70 kg N/ha; on 4 ha
    assert row.tilfoert_kg == Decimal("496.0") and row.tilfoert_kg_ha == Decimal("124.0")
    assert row.balance_kg == Decimal("-24.0")


def test_nitrogen_page(client, user, app_db):
    with Session(app_db) as db:
        field_with_plan(db)
        db.commit()
    login(client, user)
    page = client.get("/bedrift/kvaelstof?saeson=2027")
    assert page.status_code == 200
    text = page.text
    assert "Vårbyg" in text and "136 kg/ha" in text and "Vinterraps" in text and "472 kg" in text
    assert "-24" in text or "−24" in text
    steps = client.get(
        "/plan/trin?saeson=2027"
    ).text  # P10 (PO 2026-12-11): linked from step 3, not a tab
    assert 'href="/bedrift/kvaelstof?saeson=2027"' in steps


def test_phosphorus_potassium_and_the_soil_sample(db):
    """V15: the crop's P norm, P and K applied, and the latest soil sample beside them."""
    from markregister import jordproever

    v = field_with_plan(db)
    jordproever.add_manual(
        db, v.mark_id, date(2025, 3, 1), {"rt": "5,8", "pt": "2,1", "kt": "6"}, None, None
    )
    nk = inputs.create(db, inputs.parse_form("goedning", "NPK 21-3-10", "kg", "", "21", "3", "10"))
    area = db.scalar(select(Dyrkningsomraade.id).where(Dyrkningsomraade.mark_version_id == v.id))
    plan.plan_work(
        db,
        2027,
        [area],
        plan.PlannedWork("goedskning", date(2027, 4, 2), input_id=nk.id, dosis_pr_ha=Decimal(100)),
        None,
    )
    (row,) = kvaelstof.per_field(db, 2027)
    assert row.norm.fosfor_kg_ha == 22  # spring barley, column 19
    assert row.fosfor_tilfoert_kg_ha == Decimal("3.0") and row.kalium_tilfoert_kg_ha == Decimal(
        "10.0"
    )
    assert row.jordproeve["rt"] == 5.8 and row.jordproeve["dato"] == date(2025, 3, 1)
