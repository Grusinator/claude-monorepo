"""New farms and invitations (F3)."""

import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from markregister import bedrifter, cli, invitationer
from markregister.models import Bedrift, BrugerBedrift, Invitation
from tests.helpers import csrf_from, login, submit_code, submit_password


def test_an_invitation_works_once_and_only_in_time(db):
    farm = invitationer.create_farm(db, "Agård")
    inv, token = invitationer.invite(db, farm.id, "Ny@Example.com", "medarbejder", None)
    assert inv.email == "ny@example.com" and inv.token_hash != token  # only the hash is kept
    done = invitationer.accept_new(db, token, "Ny Bruger", "Rug og havre 2027!")
    assert done.two_factor and len(done.two_factor.recovery_codes) == 10
    row = db.get(BrugerBedrift, (done.bruger.id, farm.id))
    assert row.rolle == "medarbejder"
    with pytest.raises(invitationer.InvitationError, match="allerede brugt"):
        invitationer.accept_new(db, token, "Igen", "Rug og havre 2027!")
    inv2, token2 = invitationer.invite(db, farm.id, "sen@example.com", "ejer", None)
    inv2.udloeber -= timedelta(days=8)
    with pytest.raises(invitationer.InvitationError, match="udløbet"):
        invitationer.find(db, token2)
    with pytest.raises(invitationer.InvitationError, match="findes ikke"):
        invitationer.find(db, "gæt")
    _, token3 = invitationer.invite(db, farm.id, "ny@example.com", "ejer", None)
    with pytest.raises(invitationer.InvitationError, match="findes allerede en bruger"):
        invitationer.accept_new(db, token3, "Dublet", "Rug og havre 2027!")


def test_the_owner_invites_and_the_new_user_sees_only_that_farm(client, user, app_db, make_user):
    from markregister.main import app

    with Session(app_db) as db:
        a, b = Bedrift(navn="Agård"), Bedrift(navn="Bgård")
        db.add_all([a, b])
        db.commit()
        bedrifter.join(db, user.id, a.id, "ejer")
        db.commit()
        a_id = a.id
    login(client, user)
    page = client.get("/bedrift/brugere")
    assert page.status_code == 200 and "Brugere på Agård" in page.text
    r = client.post(
        "/bedrift/brugere",
        data={"csrf_token": csrf_from(page), "email": "bo@example.com", "rolle": "medarbejder"},
    )
    link = re.search(r'value="(https://testserver/invitation/[^"]+)"', r.text).group(1)
    path = link.removeprefix("https://testserver")
    new = TestClient(app, base_url="https://testserver", follow_redirects=False)
    form = new.get(path)
    assert form.status_code == 200 and "Agård" in form.text and "bo@example.com" in form.text
    done = new.post(
        path,
        data={
            "csrf_token": csrf_from(form),
            "navn": "Bo",
            "kodeord": "Rug og havre 2027!",
            "kodeord2": "Rug og havre 2027!",
        },
    )
    assert done.status_code == 200 and "<svg" in done.text and "Velkommen, Bo" in done.text
    code = re.search(r"<code>([^<]+)</code>", done.text).group(1)
    assert new.get(path).status_code == 410  # used
    assert submit_password(new, "bo@example.com", "Rug og havre 2027!").status_code == 303
    assert submit_code(new, code).status_code == 303
    assert new.get("/bedrift/brugere").status_code == 403  # an employee cannot invite
    with Session(app_db) as db:
        assert {
            m.bedrift_id
            for m in db.scalars(select(BrugerBedrift).where(BrugerBedrift.rolle == "medarbejder"))
        } == {a_id}
    assert 'action="/bedrift/skift"' not in new.get("/lager").text  # one farm only


def test_command_line_makes_a_farm_and_an_invitation(app_db, monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_engine", lambda: app_db)
    assert cli.main(["opret-bedrift", "--navn", "Cgård"]) == 0
    with Session(app_db) as db:
        farm = db.scalar(select(Bedrift).where(Bedrift.navn == "Cgård"))
    assert cli.main(["inviter", "--bedrift-id", str(farm.id), "--email", "c@example.com"]) == 0
    out = capsys.readouterr().out
    assert "/invitation/" in out
    with Session(app_db) as db:
        assert (
            db.scalar(select(Invitation).where(Invitation.email == "c@example.com")).rolle == "ejer"
        )
