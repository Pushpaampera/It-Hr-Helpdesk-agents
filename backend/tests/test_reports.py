"""Reports (routers/reports.py): who may see what, that the figures add up, the CSV / Excel
exports, and the protection against spreadsheet formula injection.

Read-only: these tests only sign in and call GET endpoints (sign-in doesn't write either), and
the formula-injection checks use hand-made rows in memory, so no data is created or changed."""
import csv
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.db import check_db_connection
from app.main import app
from app.routers import reports

client = TestClient(app)
PASSWORD = "Demo@1234"
EMMA, IVAN, HANNAH, ALEX = "emma.employee@acme.test", "ivan.it@acme.test", "hannah.hr@acme.test", "alex.admin@acme.test"
ENDPOINTS = ("/summary", "/monthly", "/breakdown", "/export.csv", "/export.xlsx")
_tokens: dict[str, dict] = {}

needs_db = pytest.mark.skipif(not check_db_connection()[0], reason="requires a seeded database")


def _h(email: str) -> dict:
    if email not in _tokens:
        res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert res.status_code == 200, res.text
        _tokens[email] = {"Authorization": f"Bearer {res.json()['access_token']}"}
    return _tokens[email]


def _get(email: str, path: str, **params):
    return client.get(f"/api/reports{path}", headers=_h(email), params=params)


# ---------- formula injection (no database needed) ----------

@pytest.mark.parametrize("raw", ["=1+1", "+SUM(A1)", "-2+3", "@cmd", "\t=1", "\r=1",
                                 '=HYPERLINK("http://evil.test","click")'])
def test_safe_cell_prefixes_formula_text(raw):
    assert reports.safe_cell(raw) == "'" + raw


@pytest.mark.parametrize("value", ["Laptop won't boot", "", "a=b", "VPN - error 619", 5, -5, 0.25, None])
def test_safe_cell_leaves_normal_values_alone(value):
    assert reports.safe_cell(value) == value


_EVIL_SECTIONS = [
    ("Tickets", ["Number", "Summary"],
     [["T-1", "=HYPERLINK(\"http://evil.test\")"], ["T-2", "+1"], ["T-3", "-1"], ["T-4", "@SUM(1)"],
      ["T-5", "plain text"], ["T-6", 42]]),
]


def test_csv_export_neutralises_formulas():
    rows = list(csv.reader(io.StringIO(reports.render_csv(_EVIL_SECTIONS))))
    summaries = [r[1] for r in rows[2:]]
    assert summaries[:4] == ["'=HYPERLINK(\"http://evil.test\")", "'+1", "'-1", "'@SUM(1)"]
    assert summaries[4:] == ["plain text", "42"]


def test_xlsx_export_neutralises_formulas():
    wb = load_workbook(io.BytesIO(reports.render_xlsx(_EVIL_SECTIONS)))
    ws = wb["Tickets"]
    cells = [ws.cell(row=i, column=2) for i in range(2, 8)]
    assert all(c.data_type != "f" for c in cells), "no cell may be stored as a formula"
    assert [c.value for c in cells[:4]] == ["'=HYPERLINK(\"http://evil.test\")", "'+1", "'-1", "'@SUM(1)"]
    assert cells[4].value == "plain text" and cells[5].value == 42


def test_xlsx_export_drops_control_characters():
    wb = load_workbook(io.BytesIO(reports.render_xlsx([("Tickets", ["Summary"], [["bad\x00\x07text"]])])))
    assert wb["Tickets"]["A2"].value == "badtext"


# ---------- access: checked on the server ----------

@needs_db
def test_requires_sign_in():
    for path in ENDPOINTS:
        assert client.get(f"/api/reports{path}").status_code == 401


@needs_db
@pytest.mark.parametrize("email", [EMMA, IVAN])
def test_employee_and_it_support_are_refused(email):
    for path in ENDPOINTS:
        assert _get(email, path).status_code == 403, path


@needs_db
def test_hr_gets_hr_only_by_default():
    for path in ENDPOINTS:
        assert _get(HANNAH, path).status_code == 200, path
    assert _get(HANNAH, "/summary").json()["team"] == "hr"


@needs_db
@pytest.mark.parametrize("team", ["all", "it", "IT"])
def test_hr_cannot_ask_for_other_teams(team):
    for path in ENDPOINTS:
        assert _get(HANNAH, path, team=team).status_code == 403, path


@needs_db
@pytest.mark.parametrize("team", ["all", "it", "hr"])
def test_admin_sees_every_team(team):
    for path in ENDPOINTS:
        assert _get(ALEX, path, team=team).status_code == 200, path
    assert _get(ALEX, "/summary", team=team).json()["team"] == team


@needs_db
def test_admin_defaults_to_all():
    assert _get(ALEX, "/summary").json()["team"] == "all"


@needs_db
@pytest.mark.parametrize("params", [{"days": 7}, {"days": 0}, {"days": -30}, {"days": 10000}, {"team": "finance"}])
def test_bad_filters_are_rejected(params):
    assert _get(ALEX, "/summary", **params).status_code == 422


# ---------- the figures add up ----------

@needs_db
@pytest.mark.parametrize("team", ["all", "it", "hr"])
@pytest.mark.parametrize("days", reports.ALLOWED_DAYS)
def test_summary_is_consistent(team, days):
    s = _get(ALEX, "/summary", team=team, days=days).json()
    assert s["days"] == days
    assert s["solved_by_ai"] + s["escalated_to_staff"] <= s["conversations"]
    assert s["tickets_open"] + s["resolved_by_staff"] == s["tickets_total"]
    assert s["tickets_overdue"] <= s["tickets_open"]
    if s["solved_by_ai"] + s["escalated_to_staff"]:
        assert s["ai_solved_rate"] == round(s["solved_by_ai"] / (s["solved_by_ai"] + s["escalated_to_staff"]), 4)
    else:
        assert s["ai_solved_rate"] is None  # nothing to measure is "—", never 0%
    assert s["avg_rating"] is None or 1 <= s["avg_rating"] <= 5
    assert s["ai_cost_usd"] >= 0
    if team == "it":
        assert s["leave_requests"] is None
    else:
        lv = s["leave_requests"]
        assert lv["pending"] + lv["approved"] + lv["rejected"] <= lv["total"]


@needs_db
@pytest.mark.parametrize("team", ["all", "it", "hr"])
@pytest.mark.parametrize("days", reports.ALLOWED_DAYS)
def test_monthly_adds_up_to_summary(team, days):
    s = _get(ALEX, "/summary", team=team, days=days).json()
    months = _get(ALEX, "/monthly", team=team, days=days).json()["months"]
    labels = [m["month"] for m in months]
    assert labels == sorted(labels) and len(labels) == len(set(labels))
    assert 1 <= len(months) <= days // 28 + 2
    assert sum(m["conversations"] for m in months) == s["conversations"]
    assert sum(m["solved_by_ai"] for m in months) == s["solved_by_ai"]
    assert sum(m["tickets_created"] for m in months) == s["tickets_total"]
    assert sum(m["tickets_resolved"] for m in months) <= s["resolved_by_staff"]
    assert abs(sum(m["ai_cost_usd"] for m in months) - s["ai_cost_usd"]) < 0.001
    for m in months:
        if m["solved_by_ai"] + m["escalated_to_staff"] == 0:
            assert m["ai_solved_rate"] is None, m["month"]


@needs_db
@pytest.mark.parametrize("team", ["all", "it", "hr"])
def test_breakdown_adds_up_to_summary(team):
    s = _get(ALEX, "/summary", team=team, days=365).json()
    b = _get(ALEX, "/breakdown", team=team, days=365).json()
    for key in ("by_status", "by_priority", "by_category"):
        assert sum(x["count"] for x in b[key]) == s["tickets_total"], key
    assert [t["team"] for t in b["by_team"]] == (["IT", "HR"] if team == "all" else [reports.TEAM_LABEL[team]])
    if team != "all":
        row = b["by_team"][0]
        assert row["tickets"] == s["tickets_total"] and row["overdue"] == s["tickets_overdue"]
        assert row["solved_by_ai"] == s["solved_by_ai"]


@needs_db
def test_hr_report_has_no_it_tickets():
    b = _get(HANNAH, "/breakdown", days=365).json()
    assert {x["category"] for x in b["by_category"]} <= {"HR"}
    assert _get(HANNAH, "/summary", days=365).json() | {"generated_at": ""} == \
        _get(ALEX, "/summary", team="hr", days=365).json() | {"generated_at": ""}


# ---------- exports over the real data ----------

@needs_db
def test_csv_export_download():
    res = _get(ALEX, "/export.csv", team="all", days=90)
    assert res.headers["content-type"].startswith("text/csv")
    assert 'attachment; filename="helpdesk-report-all-90d-' in res.headers["content-disposition"]
    text = res.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    titles = [r[0] for r in rows if len(r) == 1]
    assert titles == ["Summary", "Monthly", "Breakdown", "Tickets"]
    for row in rows:
        for cell in row:
            assert not cell.startswith(("=", "+", "-", "@")), cell


@needs_db
def test_xlsx_export_download():
    res = _get(HANNAH, "/export.xlsx", days=365)
    assert res.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert 'filename="helpdesk-report-hr-365d-' in res.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(res.content))
    assert wb.sheetnames == ["Summary", "Monthly", "Breakdown", "Tickets"]
    tickets = wb["Tickets"]
    categories = {tickets.cell(row=i, column=3).value for i in range(2, tickets.max_row + 1)}
    assert categories <= {"HR"}
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                assert c.data_type != "f"
