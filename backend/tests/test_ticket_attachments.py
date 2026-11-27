"""Files on tickets (routers/tickets.py attachments, app/ticket_files.py): who can add, see,
download and remove them, the size / count / type limits, and that a refused upload saves
nothing. Uses the seeded demo accounts; every ticket created here (and with it its messages and
files) is deleted again afterwards."""
import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import ticket_files
from app.agents import ticketing
from app.db import check_db_connection, get_engine
from app.main import app

pytestmark = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")

client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, IVAN, HANNAH, ALEX = "emma.employee@acme.test", "ivan.it@acme.test", "hannah.hr@acme.test", "alex.admin@acme.test"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n%test\n"
_tokens: dict[str, dict] = {}


def _h(email: str) -> dict:
    if email not in _tokens:
        res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert res.status_code == 200, res.text
        _tokens[email] = {"Authorization": f"Bearer {res.json()['access_token']}"}
    return _tokens[email]


def _user_id(email: str) -> str:
    with get_engine().connect() as conn:
        return str(conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar_one())


def _office(main_part: str, macro: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(main_part, "<doc/>")
        if macro:
            z.writestr("word/vbaProject.bin", b"macro")
    return buf.getvalue()


@pytest.fixture
def ticket():
    created: list[str] = []

    def _make(route: str = "IT") -> str:
        t = ticketing.create_ticket(_user_id(EMMA), None, route, "Test ticket: my screen flickers", {"original_question": "x"})
        created.append(t["ticket_id"])
        return t["ticket_id"]

    yield _make
    with get_engine().begin() as conn:
        for tid in created:
            conn.execute(text("DELETE FROM notifications WHERE link LIKE :l"), {"l": f"%{tid}%"})
            conn.execute(text("DELETE FROM tickets WHERE id = :id"), {"id": tid})


def _attach(tid: str, who: str, files: list[tuple[str, bytes]], body: str = "", kind: str = "reply"):
    return client.post(
        f"/api/tickets/{tid}/attachments", headers=_h(who),
        files=[("files", (name, data, "application/octet-stream")) for name, data in files],
        data={"body": body, "kind": kind},
    )


def _files(detail: dict) -> list[dict]:
    return [a for e in detail["events"] for a in e["attachments"]]


def _stored(tid: str) -> int:
    with get_engine().connect() as conn:
        return conn.execute(text("SELECT count(*) FROM ticket_attachments WHERE ticket_id = :t"), {"t": tid}).scalar_one()


# ---------- adding and downloading ----------

def test_employee_attaches_a_screenshot_and_staff_can_download_it(ticket):
    tid = ticket()
    res = _attach(tid, EMMA, [("error screen.png", PNG)], body="Here is the error")
    assert res.status_code == 200, res.text
    message = next(e for e in res.json()["events"] if e["attachments"])
    assert message["type"] == "employee_reply" and message["note"] == "Here is the error"
    file = message["attachments"][0]
    assert file["filename"] == "error screen.png" and file["content_type"] == "image/png"
    assert file["size_bytes"] == len(PNG) and file["can_remove"] is True
    assert "data" not in file  # contents never travel with the ticket

    dl = client.get(f"/api/tickets/{tid}/attachments/{file['id']}", headers=_h(IVAN))
    assert dl.status_code == 200
    assert dl.content == PNG
    assert dl.headers["content-type"] == "image/png"
    assert dl.headers["content-disposition"].startswith("attachment;")
    assert dl.headers["x-content-type-options"] == "nosniff"


def test_files_without_a_message_get_a_short_note(ticket):
    tid = ticket()
    detail = _attach(tid, EMMA, [("a.pdf", PDF), ("b.txt", b"log line\n")]).json()
    message = next(e for e in detail["events"] if e["attachments"])
    assert message["note"] == "Shared 2 files."
    assert [f["content_type"] for f in message["attachments"]] == ["application/pdf", "text/plain"]


def test_word_excel_and_text_files_are_accepted(ticket):
    tid = ticket()
    res = _attach(tid, EMMA, [
        ("notes.docx", _office("word/document.xml")), ("sheet.xlsx", _office("xl/workbook.xml")),
        ("data.csv", "naïve,café\n".encode("cp1252")), ("app.log", b"ERROR 42\n"),
    ])
    assert res.status_code == 200, res.text
    assert len(_files(res.json())) == 4


def test_notification_mentions_the_files(ticket):
    tid = ticket()
    _attach(tid, IVAN, [("fix-steps.pdf", PDF)], body="Try these steps")
    with get_engine().connect() as conn:
        body = conn.execute(
            text("SELECT body FROM notifications WHERE link LIKE :l AND user_id = :u ORDER BY created_at DESC LIMIT 1"),
            {"l": f"%{tid}%", "u": _user_id(EMMA)},
        ).scalar_one()
    assert "Try these steps" in body and "Attached: fix-steps.pdf" in body


# ---------- refused files save nothing ----------

@pytest.mark.parametrize("name,data", [
    ("setup.exe", b"MZ\x90\x00"),
    ("drawing.svg", b"<svg><script>alert(1)</script></svg>"),
    ("page.html", b"<html></html>"),
    ("bundle.zip", _office("word/document.xml")),
    ("fake.png", b"MZ\x90\x00 not a picture"),
    ("fake.pdf", b"<html>not a pdf</html>"),
    ("macro.docx", _office("word/document.xml", macro=True)),
    ("binary.txt", b"abc\x00def"),
    ("empty.txt", b""),
])
def test_unsafe_or_fake_files_are_refused(ticket, name, data):
    tid = ticket()
    res = _attach(tid, EMMA, [(name, data)], body="see attached")
    assert res.status_code == 400, res.text
    assert _stored(tid) == 0


def test_size_and_count_limits(ticket):
    tid = ticket()
    too_big = b"a" * (ticket_files.MAX_FILE_BYTES + 1)
    res = _attach(tid, EMMA, [("big.txt", too_big)])
    assert res.status_code == 400 and "10 MB" in res.json()["detail"]
    res = _attach(tid, EMMA, [(f"f{i}.txt", b"x") for i in range(ticket_files.MAX_FILES_PER_MESSAGE + 1)])
    assert res.status_code == 400 and "up to 5" in res.json()["detail"]
    assert _stored(tid) == 0


def test_one_bad_file_refuses_the_whole_message(ticket):
    tid = ticket()
    with get_engine().connect() as conn:
        before = conn.execute(text("SELECT count(*) FROM ticket_events WHERE ticket_id = :t"), {"t": tid}).scalar_one()
    res = _attach(tid, EMMA, [("ok.png", PNG), ("bad.exe", b"MZ")], body="two files")
    assert res.status_code == 400
    with get_engine().connect() as conn:
        after = conn.execute(text("SELECT count(*) FROM ticket_events WHERE ticket_id = :t"), {"t": tid}).scalar_one()
    assert after == before and _stored(tid) == 0


def test_file_names_are_cleaned():
    assert ticket_files.clean_filename("../../etc/passwd.txt") == "passwd.txt"
    assert ticket_files.clean_filename("C:\\Users\\emma\\shot.png") == "shot.png"
    assert ticket_files.clean_filename("bad\x00\x1fname.pdf") == "badname.pdf"
    long = ticket_files.clean_filename("x" * 300 + ".pdf")
    assert len(long) == ticket_files.MAX_NAME_CHARS and long.endswith(".pdf")


# ---------- who can see ----------

def test_people_who_cant_see_the_ticket_cant_get_its_files(ticket):
    tid = ticket("IT")
    file_id = _files(_attach(tid, EMMA, [("a.png", PNG)]).json())[0]["id"]
    # HR don't see IT tickets, so neither the ticket nor its file exists for them.
    assert client.get(f"/api/tickets/{tid}/attachments/{file_id}", headers=_h(HANNAH)).status_code == 404
    assert client.delete(f"/api/tickets/{tid}/attachments/{file_id}", headers=_h(HANNAH)).status_code == 404
    assert client.get(f"/api/tickets/{tid}/attachments/{file_id}", headers=_h(ALEX)).status_code == 200


def test_a_file_on_an_internal_note_is_staff_only(ticket):
    tid = ticket()
    res = _attach(tid, IVAN, [("internal.log", b"server trace\n")], body="for the team", kind="internal")
    assert res.status_code == 200
    file_id = _files(res.json())[0]["id"]
    employee_view = client.get(f"/api/tickets/{tid}", headers=_h(EMMA)).json()
    assert _files(employee_view) == []
    assert client.get(f"/api/tickets/{tid}/attachments/{file_id}", headers=_h(EMMA)).status_code == 404
    assert client.get(f"/api/tickets/{tid}/attachments/{file_id}", headers=_h(IVAN)).status_code == 200


def test_a_file_from_another_ticket_is_not_found(ticket):
    first, second = ticket(), ticket()
    file_id = _files(_attach(first, EMMA, [("a.png", PNG)]).json())[0]["id"]
    assert client.get(f"/api/tickets/{second}/attachments/{file_id}", headers=_h(EMMA)).status_code == 404
    assert client.get(f"/api/tickets/{first}/attachments/not-a-uuid", headers=_h(EMMA)).status_code == 422


# ---------- same rules as messages ----------

def test_staff_cant_reply_with_files_on_a_finished_ticket_but_can_add_a_note(ticket):
    tid = ticket()
    assert client.patch(f"/api/tickets/{tid}", headers=_h(IVAN), json={"status": "resolved", "resolution": "Replaced the cable."}).status_code == 200
    assert _attach(tid, IVAN, [("a.png", PNG)], kind="reply").status_code == 409
    assert _stored(tid) == 0
    assert _attach(tid, IVAN, [("a.png", PNG)], kind="internal").status_code == 200


def test_employee_file_on_a_resolved_ticket_reopens_it(ticket):
    tid = ticket()
    client.patch(f"/api/tickets/{tid}", headers=_h(IVAN), json={"status": "resolved", "resolution": "Restarted it."})
    detail = _attach(tid, EMMA, [("still-broken.png", PNG)], body="Still broken").json()
    assert detail["ticket"]["status"] in ("open", "in_progress")
    assert any(e["type"] == "reopened" for e in detail["events"])


# ---------- removing ----------

def test_only_the_uploader_or_an_admin_can_remove_a_file(ticket):
    tid = ticket()
    ivans = _files(_attach(tid, IVAN, [("steps.pdf", PDF)], body="steps").json())[0]
    emmas_view = client.get(f"/api/tickets/{tid}", headers=_h(EMMA)).json()
    assert _files(emmas_view)[0]["can_remove"] is False
    assert client.delete(f"/api/tickets/{tid}/attachments/{ivans['id']}", headers=_h(EMMA)).status_code == 403

    emmas = _files(_attach(tid, EMMA, [("photo.png", PNG)]).json())
    emmas = next(f for f in emmas if f["filename"] == "photo.png")
    res = client.delete(f"/api/tickets/{tid}/attachments/{emmas['id']}", headers=_h(EMMA))
    assert res.status_code == 200
    assert any(e["type"] == "attachment_removed" and "photo.png" in e["note"] for e in res.json()["events"])

    res = client.delete(f"/api/tickets/{tid}/attachments/{ivans['id']}", headers=_h(ALEX))
    assert res.status_code == 200
    assert _stored(tid) == 0
    assert client.get(f"/api/tickets/{tid}/attachments/{ivans['id']}", headers=_h(IVAN)).status_code == 404


def test_plain_messages_still_work(ticket):
    tid = ticket()
    res = client.post(f"/api/tickets/{tid}/messages", headers=_h(EMMA), json={"body": "Any news?"})
    assert res.status_code == 200
    reply = next(e for e in res.json()["events"] if e["type"] == "employee_reply")
    assert reply["note"] == "Any news?" and reply["attachments"] == []
