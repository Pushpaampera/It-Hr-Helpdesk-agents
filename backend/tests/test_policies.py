"""Managing company policies (app/routers/policies.py): HR see and manage only HR policies, IT
support only IT policies (the other team's can't be listed, opened or searched), admins both,
employees none; a saved policy is searchable by the assistant straight
away; updates keep the earlier version; a removed policy disappears from the page and the search;
files are read (txt, docx, pdf) but nothing is stored until Save. Requires a migrated + seeded
database. Every policy these tests create is deleted afterwards."""
import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import check_db_connection, get_engine
from app.main import app
from app.rag.retriever import retrieve

client = TestClient(app)
PASSWORD = "Demo@1234"
PREFIX = "ZZ Test Policy"
EMMA, IVAN, HANNAH, ALEX = (
    "emma.employee@acme.test", "ivan.it@acme.test", "hannah.hr@acme.test", "alex.admin@acme.test",
)


def _db_available() -> bool:
    ok, _ = check_db_connection()
    return ok


pytestmark = pytest.mark.skipif(not _db_available(), reason="requires a seeded database")


@pytest.fixture(autouse=True, scope="module")
def _remove_test_policies():
    yield
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM notifications WHERE kind = 'policy' AND title LIKE :p"), {"p": f"%{PREFIX}%"})
        conn.execute(text("DELETE FROM audit_log WHERE action LIKE 'policy_%' AND detail->>'title' LIKE :p"),
                     {"p": f"{PREFIX}%"})
        # kb_chunks and knowledge_article_versions go with the article (ON DELETE CASCADE).
        conn.execute(text("DELETE FROM knowledge_articles WHERE title LIKE :p"), {"p": f"{PREFIX}%"})


_tokens: dict[str, dict] = {}


def _h(email: str) -> dict:
    if email not in _tokens:
        res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert res.status_code == 200, res.text
        _tokens[email] = {"Authorization": f"Bearer {res.json()['access_token']}"}
    return _tokens[email]


def _new(who: str, dept: str, name: str, body: str | None = None, notify: bool = False):
    return client.post("/api/kb/articles", headers=_h(who), json={
        "dept": dept, "title": f"{PREFIX} {name}", "category": "Testing",
        "body": body or f"## Rules\nThe {name} rule applies to everyone in the company from 1 January.",
        "notify_everyone": notify,
    })


def _hit_ids(query: str, dept: str) -> set[str]:
    return {r["article_id"] for r in retrieve(query, strategy="lexical_heavy", dept=dept, top_k=10)}


def test_employee_cannot_list_add_or_read_files():
    assert client.get("/api/kb/articles", headers=_h(EMMA)).status_code == 403
    assert _new(EMMA, "HR", "Employee attempt").status_code == 403
    res = client.post("/api/kb/extract-text", headers=_h(EMMA), files={"file": ("a.txt", b"Some policy text here, long enough.")})
    assert res.status_code == 403


def test_each_team_manages_only_its_own_department():
    assert _new(HANNAH, "HR", "Hannah HR").status_code == 201
    assert _new(HANNAH, "IT", "Hannah IT").status_code == 403
    assert _new(IVAN, "IT", "Ivan IT").status_code == 201
    assert _new(IVAN, "HR", "Ivan HR").status_code == 403
    assert _new(ALEX, "IT", "Alex IT").status_code == 201
    assert _new(ALEX, "HR", "Alex HR").status_code == 201


def test_list_says_what_each_person_can_manage():
    assert client.get("/api/kb/articles", headers=_h(HANNAH)).json()["manage_departments"] == ["HR"]
    assert client.get("/api/kb/articles", headers=_h(IVAN)).json()["manage_departments"] == ["IT"]
    assert client.get("/api/kb/articles", headers=_h(ALEX)).json()["manage_departments"] == ["IT", "HR"]
    created = _new(HANNAH, "HR", "Listed").json()
    listed = {p["id"]: p for p in client.get("/api/kb/articles", headers=_h(ALEX)).json()["policies"]}
    assert listed[created["id"]]["updated_by_name"] == "Hannah HR"
    assert listed[created["id"]]["changed_in_app"] is True


def test_new_policy_is_searchable_by_the_assistant_straight_away():
    created = _new(HANNAH, "HR", "Quokka", body="## Allowance\nEvery employee gets a quokkaberry allowance each month.").json()
    assert created["id"] in _hit_ids("quokkaberry allowance", "HR")
    assert created["id"] not in _hit_ids("quokkaberry allowance", "IT")


def test_it_support_never_sees_hr_policies_and_hr_never_sees_it_policies():
    hr_policy = _new(HANNAH, "HR", "Hidden from IT", body="## Rules\nThe echidnafund pays for one course a year.").json()
    it_policy = _new(IVAN, "IT", "Hidden from HR", body="## Rules\nThe bilbyscan checks laptops every Monday.").json()

    ivan_list = client.get("/api/kb/articles", headers=_h(IVAN)).json()["policies"]
    hannah_list = client.get("/api/kb/articles", headers=_h(HANNAH)).json()["policies"]
    assert ivan_list and {p["dept"] for p in ivan_list} == {"IT"}
    assert hannah_list and {p["dept"] for p in hannah_list} == {"HR"}

    # Opening the other team's policy, or its earlier versions: not found.
    assert client.get(f"/api/kb/articles/{hr_policy['id']}", headers=_h(IVAN)).status_code == 404
    assert client.get(f"/api/kb/articles/{hr_policy['id']}/versions", headers=_h(IVAN)).status_code == 404
    assert client.get(f"/api/kb/articles/{it_policy['id']}", headers=_h(HANNAH)).status_code == 404
    assert client.get(f"/api/kb/articles/{it_policy['id']}", headers=_h(ALEX)).status_code == 200

    # Searching: asking for the other team is refused; a plain search only covers their own.
    assert client.get("/api/kb/search?q=echidnafund&dept=HR", headers=_h(IVAN)).status_code == 403
    assert client.get("/api/kb/compare?q=echidnafund&dept=HR", headers=_h(IVAN)).status_code == 403
    for path in ("/api/kb/search?q=echidnafund&strategy=lexical_heavy", "/api/kb/compare?q=echidnafund"):
        res = client.get(path, headers=_h(IVAN))
        assert res.status_code == 200
        body = res.json()
        found = body["results"] if "results" in body else [r for rs in body["strategies"].values() for r in rs]
        assert found and {r["dept"] for r in found} == {"IT"}
    hannah_hits = client.get("/api/kb/search?q=bilbyscan&strategy=lexical_heavy", headers=_h(HANNAH)).json()["results"]
    assert {r["dept"] for r in hannah_hits} <= {"HR"}
    assert it_policy["id"] not in {r["article_id"] for r in hannah_hits}


def test_same_title_twice_is_refused():
    assert _new(HANNAH, "HR", "Twice").status_code == 201
    res = _new(HANNAH, "HR", "Twice")
    assert res.status_code == 409
    assert "already" in res.json()["detail"]


def test_too_short_text_is_refused():
    assert _new(HANNAH, "HR", "Short", body="Too short").status_code == 422


def test_adding_to_a_policy_keeps_the_old_text_and_the_earlier_version():
    created = _new(HANNAH, "HR", "Append", body="## Rules\nDesks are booked through the front office.").json()
    res = client.put(f"/api/kb/articles/{created['id']}", headers=_h(HANNAH), json={
        "mode": "append", "text": "From March, desks are booked with the wombatdesk app.", "notify_everyone": False,
    })
    assert res.status_code == 200, res.text
    assert res.json()["version"] == 2

    article = client.get(f"/api/kb/articles/{created['id']}", headers=_h(HANNAH)).json()["article"]
    assert "Desks are booked through the front office." in article["body"]
    assert "## Update (" in article["body"]
    assert article["body"].rstrip().endswith("wombatdesk app.")
    assert article["title"] == created["title"]

    versions = client.get(f"/api/kb/articles/{created['id']}/versions", headers=_h(HANNAH)).json()["versions"]
    assert [v["version"] for v in versions] == [1]
    assert versions[0]["body"] == "## Rules\nDesks are booked through the front office."
    assert versions[0]["written_by_name"] == "Hannah HR"
    assert created["id"] in _hit_ids("wombatdesk", "HR")


def test_replacing_a_policy_changes_its_title_and_text():
    created = _new(ALEX, "IT", "Replace", body="## Rules\nOld printers are collected on Fridays by IT.").json()
    res = client.put(f"/api/kb/articles/{created['id']}", headers=_h(IVAN), json={
        "mode": "replace", "title": f"{PREFIX} Replaced", "category": "Printer",
        "text": "## Rules\nOld printers are recycled through the platypusbin scheme.", "notify_everyone": False,
    })
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["title"], body["category"], body["version"]) == (f"{PREFIX} Replaced", "Printer", 2)
    assert body["source_name"] == "Written in HelpDesk"
    article = client.get(f"/api/kb/articles/{created['id']}", headers=_h(IVAN)).json()["article"]
    assert "Fridays" not in article["body"]
    assert created["id"] in _hit_ids("platypusbin", "IT")
    # The old text is gone from what the assistant searches, not just from the page.
    with get_engine().connect() as conn:
        chunks = conn.execute(text("SELECT text FROM kb_chunks WHERE article_id = :id"), {"id": created["id"]}).scalars().all()
    assert chunks and not any("Fridays" in c for c in chunks)


def test_other_team_cannot_update_or_remove():
    created = _new(HANNAH, "HR", "Protected").json()
    update = {"mode": "append", "text": "IT should not be able to add this line.", "notify_everyone": False}
    # 404, not 403: for IT support an HR policy doesn't exist.
    assert client.put(f"/api/kb/articles/{created['id']}", headers=_h(IVAN), json=update).status_code == 404
    assert client.delete(f"/api/kb/articles/{created['id']}", headers=_h(IVAN)).status_code == 404
    assert client.delete(f"/api/kb/articles/{created['id']}", headers=_h(EMMA)).status_code == 403


def test_removed_policy_disappears_from_the_page_and_the_assistant():
    created = _new(HANNAH, "HR", "Removed", body="## Rules\nThe numbatpass lets you park in the north lot.").json()
    assert created["id"] in _hit_ids("numbatpass", "HR")
    assert client.delete(f"/api/kb/articles/{created['id']}", headers=_h(HANNAH)).status_code == 200

    listed = [p["id"] for p in client.get("/api/kb/articles", headers=_h(HANNAH)).json()["policies"]]
    assert created["id"] not in listed
    assert client.get(f"/api/kb/articles/{created['id']}", headers=_h(HANNAH)).status_code == 404
    assert created["id"] not in _hit_ids("numbatpass", "HR")
    # Kept in the database, just hidden.
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT archived_at IS NOT NULL FROM knowledge_articles WHERE id = :id"),
                            {"id": created["id"]}).scalar_one()


def test_let_everyone_know_notifies_everyone_else():
    created = _new(HANNAH, "HR", "Announced", notify=True).json()
    with get_engine().connect() as conn:
        rows = conn.execute(
            text("""SELECT u.email, n.link FROM notifications n JOIN users u ON u.id = n.user_id
                    WHERE n.kind = 'policy' AND n.title = :t"""),
            {"t": f"New HR policy: {created['title']}"},
        ).all()
    links = {email: link for email, link in rows}
    assert HANNAH not in links  # not the person who made the change
    assert links[ALEX] == f"/app/kb?article={created['id']}"  # admin can open it
    assert links[IVAN] is None  # IT support can't see HR policies, only told about it
    assert links[EMMA] is None  # employees don't have the page


def test_no_notification_when_not_asked():
    created = _new(HANNAH, "HR", "Quiet", notify=False).json()
    with get_engine().connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM notifications WHERE kind = 'policy' AND title LIKE :t"),
                             {"t": f"%{created['title']}"}).scalar_one()
    assert count == 0


# ---------------------------------------------------------------------------------- files

def _docx_bytes() -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?><w:document {ns}><w:body>'
        '<w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr><w:r><w:t>Desk Booking Policy</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Who can book</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Every employee can book a desk up to two weeks ahead.</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
        '<w:r><w:t>Cancel by 9 am</w:t></w:r></w:p>'
        '</w:body></w:document>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def _pdf_bytes(line: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({line}) Tj ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def _extract(who: str, name: str, data: bytes):
    return client.post("/api/kb/extract-text", headers=_h(who), files={"file": (name, data)})


def test_reads_a_text_file():
    res = _extract(HANNAH, "dress_code-2027.txt", "## Dress code\r\nSmart casual on weekdays.\r\n\r\n\r\n\r\nJeans on Fridays.".encode())
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["text"] == "## Dress code\nSmart casual on weekdays.\n\nJeans on Fridays."
    assert body["suggested_title"] == "dress code 2027"


def test_reads_a_word_file_with_headings_and_lists():
    res = _extract(IVAN, "desk.docx", _docx_bytes())
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["suggested_title"] == "Desk Booking Policy"
    assert "## Who can book" in body["text"]
    assert "- Cancel by 9 am" in body["text"]


def test_reads_a_pdf_file():
    res = _extract(ALEX, "parking.pdf", _pdf_bytes("Visitors park in bays 1 to 10 at the main gate."))
    assert res.status_code == 200, res.text
    assert "Visitors park in bays 1 to 10" in res.json()["text"]


def test_refuses_files_it_cannot_read():
    assert _extract(HANNAH, "tool.exe", b"MZ" + b"\x00" * 100).status_code == 415
    assert _extract(HANNAH, "old.doc", b"\xd0\xcf\x11\xe0" + b"\x00" * 100).status_code == 415
    assert _extract(HANNAH, "empty.txt", b"   \n  ").status_code == 422
    assert _extract(HANNAH, "broken.docx", b"not a zip file at all").status_code == 422
    assert _extract(HANNAH, "broken.pdf", b"%PDF-1.4 nothing useful").status_code == 422
    too_big = _extract(HANNAH, "big.txt", b"a" * (10 * 1024 * 1024 + 1))
    assert too_big.status_code == 413
