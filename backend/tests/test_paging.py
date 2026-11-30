"""Page-by-page lists (GET /api/tickets/paged, GET /api/admin/audit-log/paged): 25 at a time,
newest first, with the total; the pages together are exactly the full list (no gaps, no
repeats); filters and who-sees-what work the same as the full list. Uses the seeded demo
accounts; every ticket created here is deleted afterwards."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agents import ticketing
from app.db import check_db_connection, get_engine
from app.main import app

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, IVAN, HANNAH, ALEX = "emma.employee@acme.test", "ivan.it@acme.test", "hannah.hr@acme.test", "alex.admin@acme.test"
_tokens: dict[str, dict] = {}


def _h(email: str) -> dict:
    if email not in _tokens:
        res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert res.status_code == 200, res.text
        _tokens[email] = {"Authorization": f"Bearer {res.json()['access_token']}"}
    return _tokens[email]


@pytest.fixture(scope="module")
def many_tickets():
    """30 extra tickets for Emma (IT, a few of them overdue), so the lists have more than 2 pages."""
    with get_engine().connect() as conn:
        emma = str(conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": EMMA}).scalar_one())
    ids = []
    for i in range(30):
        t = ticketing.create_ticket(emma, None, "IT", f"Paging test ticket {i}", {"original_question": "x"},
                                    priority="urgent" if i % 5 == 0 else "low")
        ids.append(t["ticket_id"])
    with get_engine().begin() as conn:  # every 5th one raised 10 hours ago: urgent (4 h) = overdue
        conn.execute(text("UPDATE tickets SET created_at = now() - interval '10 hours' "
                          "WHERE id = ANY(CAST(:ids AS uuid[])) AND priority = 'urgent'"), {"ids": ids})
    yield ids
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM tickets WHERE id = ANY(CAST(:ids AS uuid[]))"), {"ids": ids})


def _all_pages(path: str, who: str) -> tuple[list[dict], list[dict]]:
    pages, page = [], 1
    while True:
        sep = "&" if "?" in path else "?"
        res = client.get(f"{path}{sep}page={page}", headers=_h(who))
        assert res.status_code == 200, res.text
        body = res.json()
        pages.append(body)
        if page * body["page_size"] >= body["total"]:
            return pages, [item for p in pages for item in p["items"]]
        page += 1


# ---------- tickets ----------

@pytest.mark.parametrize("who,query", [
    (ALEX, ""), (IVAN, ""), (EMMA, ""), (HANNAH, ""),
    (IVAN, "?scope=overdue"), (IVAN, "?scope=mine"), (ALEX, "?status=open"), (ALEX, "?category=IT"),
])
def test_ticket_pages_are_exactly_the_full_list(many_tickets, who, query):
    full = client.get(f"/api/tickets{query}", headers=_h(who)).json()
    pages, items = _all_pages(f"/api/tickets/paged{query}", who)
    assert all(p["page_size"] == 25 and len(p["items"]) <= 25 and p["total"] == len(full) for p in pages)
    assert sorted(i["id"] for i in items) == sorted(t["id"] for t in full)
    assert len({i["id"] for i in items}) == len(items)  # no repeats across pages
    stamps = [i["created_at"] for i in items]
    assert stamps == sorted(stamps, reverse=True)  # newest first


def test_admin_sees_more_than_one_full_page(many_tickets):
    first = client.get("/api/tickets/paged", headers=_h(ALEX)).json()
    second = client.get("/api/tickets/paged?page=2", headers=_h(ALEX)).json()
    assert first["total"] >= 41 and len(first["items"]) == 25
    assert len(second["items"]) == min(25, first["total"] - 25)
    assert not {i["id"] for i in first["items"]} & {i["id"] for i in second["items"]}


def test_overdue_filter_matches_each_tickets_own_deadline(many_tickets):
    _, items = _all_pages("/api/tickets/paged?scope=overdue", ALEX)
    assert items and all(i["overdue"] for i in items)
    overdue_ids = {i["id"] for i in items}
    every = client.get("/api/tickets", headers=_h(ALEX)).json()
    assert overdue_ids == {t["id"] for t in every if t["overdue"]}


def test_employee_pages_only_hold_their_own_tickets(many_tickets):
    with get_engine().connect() as conn:
        emma = str(conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": EMMA}).scalar_one())
    _, items = _all_pages("/api/tickets/paged", EMMA)
    assert items and all(i["user_id"] == emma for i in items)
    _, hannah_items = _all_pages("/api/tickets/paged", HANNAH)
    assert not {i["id"] for i in hannah_items} & set(many_tickets)  # HR don't see IT tickets


def test_a_page_past_the_end_is_empty_and_page_zero_is_refused(many_tickets):
    res = client.get("/api/tickets/paged?page=999", headers=_h(ALEX)).json()
    assert res["items"] == [] and res["total"] > 0
    assert client.get("/api/tickets/paged?page=0", headers=_h(ALEX)).status_code == 422


# ---------- audit log ----------

def test_audit_pages_are_the_whole_log_newest_first():
    with get_engine().connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM audit_log")).scalar_one()
        newest = [str(r) for r in conn.execute(text("SELECT id FROM audit_log ORDER BY ts DESC, id DESC")).scalars()]
    # routine=true: the whole log, routine sign-ins included (the page itself leaves those out).
    pages, items = _all_pages("/api/admin/audit-log/paged?routine=true", ALEX)
    assert all(p["total"] == count and len(p["items"]) <= 25 for p in pages)
    assert [i["id"] for i in items] == newest


def test_audit_action_filter_and_admin_only():
    with get_engine().connect() as conn:
        # The most common action the page shows (routine sign-ins are left out of it).
        action = conn.execute(text("""SELECT action FROM audit_log
                                       WHERE action NOT IN ('signed_in', 'signed_out', 'sign_in_failed')
                                       GROUP BY action ORDER BY count(*) DESC LIMIT 1""")).scalar()
    if action:
        _, items = _all_pages(f"/api/admin/audit-log/paged?action={action}", ALEX)
        assert items and all(i["action"] == action for i in items)
    assert client.get("/api/admin/audit-log/paged", headers=_h(IVAN)).status_code == 403
    assert client.get("/api/admin/audit-log/paged", headers=_h(EMMA)).status_code == 403


def test_the_old_audit_list_still_works():
    res = client.get("/api/admin/audit-log?limit=6", headers=_h(ALEX))
    assert res.status_code == 200 and isinstance(res.json(), list) and len(res.json()) <= 6
