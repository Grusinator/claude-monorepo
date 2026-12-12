"""D4: the n-th done pass of a kind on an area in the season ("3. kørsel")."""

from datetime import date

from sqlalchemy.orm import Session

from markregister import aktiviteter, plan
from markregister.aktiviteter import ActivityForm
from tests.test_markside import crops, field, parts  # noqa: F401  (fixtures)


def _pass(db, mark_id, areas, day, type_="jordbearbejdning", status="udfoert"):
    form = ActivityForm(type_, mark_id, 2027, date(2027, 4, day), areas, redskab="Ukrudtsharve",
                        status=status)  # fmt: skip
    return aktiviteter.save(db, form, None).aktivitet


def test_the_third_harrowing_of_3a_is_the_third_pass(client, app_db, field, parts):  # noqa: F811
    mark_id, _ = field
    a, b = parts["3a"], parts["3b"]
    with Session(app_db) as db:
        first = _pass(db, mark_id, [a], 1)
        both = _pass(db, mark_id, [a, b], 8)
        cancelled = _pass(db, mark_id, [a], 10)
        db.flush()
        aktiviteter.cancel(db, cancelled.id, "fejl", None)
        third = _pass(db, mark_id, [a], 15)
        only_b = _pass(db, mark_id, [b], 16)
        sowing = _pass(db, mark_id, [a], 20, "saaning")
        _pass(db, mark_id, [a], 25, status="planlagt")  # planned work is not counted
        db.commit()
        numbers = {r.id: r.nummer for r in plan.done(db, 2027)}
    assert numbers[first.id] == 1 and numbers[both.id] == 2 and numbers[third.id] == 3
    assert numbers[cancelled.id] is None
    assert numbers[only_b.id] == 2 and numbers[sowing.id] == 1
    page = client.get(f"/drift?aar=2027&mark={mark_id}").text
    assert "3. kørsel" in page and "2. kørsel" in page and "1. kørsel" not in page
