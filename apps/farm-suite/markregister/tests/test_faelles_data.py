"""F2: the line between shared knowledge and each farm's own data.

Every table is either shared (no bedrift_id, no policy: crop codes, weather, statistics, users …) or
the farm's own (row-level security: its own bedrift_id, or visible through a parent that has one).
A new table must be put on one side here; the test fails until it is, so no farm data slips through
without a policy.
"""

from sqlalchemy import text

from markregister.models import Base

# Knowledge and facts that are the same for every farm, and the login machinery.
SHARED = {
    "afgroede",
    "vejr_doegn",
    "statistik_udbytte",
    "statistik_pris",
    "faellesskema_mark",
    "bruger",
    "bruger_session",
    "gendannelseskode",
    "login_fejl",
    "audit_log",
    "bruger_bedrift",
    "videns_kilde",
    "forsoeg_udbytte",
    "invitation",  # read before the user belongs to the farm; the owner's page filters on the farm
}
# The farm's own data with its own bedrift_id.
OWN = {
    "bedrift",
    "mark",
    "jordstykke",
    "aktivitet",
    "input",
    "maskine",
    "spor",
    "lagerpost",
    "mark_import",
    "jordproeve",
    "udbytte",
    "aftager",
    "salgspris",
    "scenarie",
    "skabelon",
    "vanding",
    "antagelse",
    "notat",
}
# The farm's own data, visible through a parent row.
THROUGH_PARENT = {
    "mark_version",
    "dyrkningsomraade",
    "afgroedevalg",
    "spor_punkt",
    "aktivitet_omraade",
    "aktivitet_input",
    "aktivitet_spor",
    "aktivitet_goedning",
    "aktivitet_hoest",
    "aktivitet_jordbearbejdning",
    "aktivitet_saaning",
    "aktivitet_sproejtning",
    "mark_terraen",
    "mark_fakta",
    "scenarie_mark",
    "skabelon_trin",
    "notat_foto",
    "notat_artsbud",
}
# V7: satellite pictures, saved points and fetch runs carry their own bedrift_id
OWN |= {"satellit_billede", "satellit_punkt", "satellit_koersel"}
OWN |= {"kvaelstofkurve"}  # P10: the farm's own nitrogen curves
OWN |= {"plan_trin"}  # P10: the planning steps approved
OWN |= {"markblok"}  # PO 2026-12-13: LBST field blocks fetched for the farm
OWN |= {"hydrant"}  # PO 2026-12-13: the farm's hydrants
THROUGH_PARENT |= {"blanding_del"}  # P13: parts of a seed mixture, seen through its input


def test_every_table_is_shared_or_kept_apart(migrated_engine):
    tables = set(Base.metadata.tables)
    known = SHARED | OWN | THROUGH_PARENT
    assert tables == known, (
        "Put the new table in SHARED, OWN or THROUGH_PARENT (and give farm data a policy): "
        f"{sorted(tables - known)} / gone: {sorted(known - tables)}"
    )
    with migrated_engine.connect() as conn:
        rls = dict(
            conn.execute(
                text(
                    "SELECT relname, relrowsecurity AND relforcerowsecurity FROM pg_class "
                    "WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'"
                )
            ).all()
        )
        policies = {r for (r,) in conn.execute(text("SELECT tablename FROM pg_policies"))}
    for t in OWN | THROUGH_PARENT:
        assert rls.get(t) and t in policies, f"{t} has the farm's data but no row-level security"
    for t in OWN - {"bedrift"}:
        assert "bedrift_id" in Base.metadata.tables[t].c, t
    # these name a farm (membership, active farm, audit line) but hold no farm data
    for t in SHARED - {"bruger_bedrift", "audit_log", "bruger_session", "invitation"}:
        assert not rls.get(t) and "bedrift_id" not in Base.metadata.tables[t].c, t


def test_a_new_farm_starts_with_the_standard_types_as_templates(client, user, app_db):
    """The standard fertiliser types are templates in the form, not rows: a new farm has its
    own, empty stock and picks from the same templates."""
    from tests.helpers import login

    login(client, user)
    page = client.get("/lager").text
    assert "Kvæggylle" in page and "NS 27-4" in page  # the templates
    assert "Ingen endnu" in page  # no stock of its own yet
