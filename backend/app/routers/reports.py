"""GET /api/reports/summary, /monthly, /breakdown, /export.csv, /export.xlsx — the Reports page.

Read-only figures over the existing tables (tickets, agent_runs, feedback, leave_requests; AI cost
is agent_runs.cost_usd, the same column the Costs page reads). Nothing here writes to the database.

Access (checked here, on the server): HR and admin only. Admin sees everything and may narrow it
to one team (`team=it|hr`). HR always gets HR data only; HR asking for `team=all` or `team=it` is
refused with 403. Private HR cases (hr_cases) are deliberately left out: they are HR-only and
admins must never see them, so they cannot be in a report admins can download.

Definitions (also in docs/06_DECISIONS.md):
  * Every figure counts items created in the chosen period (last 30/90/180/365 days).
  * Solved by AI  = an agent run with status 'resolved' and outcome 'resolved' (a run stopped by
                    the privacy guard is stored as resolved/blocked and is NOT counted).
  * Escalated     = an agent run that ended in a ticket (status 'escalated').
  * AI-solved rate = solved by AI / (solved by AI + escalated).
  * Resolved by staff = tickets with status 'resolved' or 'closed'.
  * Overdue       = an unfinished ticket past its response-time target (agents/ticketing.py
                    SLA_HOURS, the same rule the Tickets page uses).
  * Teams: IT = ticket categories IT + General and chats routed IT or OTHER; HR = ticket category
    HR, chats routed HR, and leave requests.

Exports are protected against spreadsheet formula injection: any text cell starting with
= + - @ (or a tab / carriage return) is prefixed with an apostrophe.
"""
import csv
import io
from dataclasses import dataclass
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agents.ticketing import FINISHED, SLA_HOURS
from app.db import get_db
from app.deps import require_roles
from app.models.user import User

router = APIRouter(prefix="/api/reports", tags=["reports"])

ALLOWED_DAYS = (30, 90, 180, 365)
TEAMS = ("all", "it", "hr")
TEAM_LABEL = {"all": "All teams", "it": "IT", "hr": "HR"}
TICKET_STATUSES = ("open", "in_progress", "waiting", "resolved", "closed")
TICKET_PRIORITIES = ("low", "medium", "high", "urgent")

# Fixed SQL fragments per team (constants, never user input).
TICKET_TEAM_SQL = {"all": "TRUE", "it": "t.category IN ('IT', 'General')", "hr": "t.category = 'HR'"}
RUN_TEAM_SQL = {"all": "TRUE", "it": "r.route IN ('IT', 'OTHER')", "hr": "r.route = 'HR'"}
FINISHED_SQL = ", ".join(f"'{s}'" for s in FINISHED)
# Built from ticketing.SLA_HOURS so the report and the Tickets page can never disagree.
SLA_HOURS_SQL = (
    "CASE t.priority "
    + " ".join(f"WHEN '{p}' THEN {int(h)}" for p, h in SLA_HOURS.items())
    + " ELSE 24 END"
)
OVERDUE_SQL = (
    f"(t.status NOT IN ({FINISHED_SQL}) "
    f"AND now() > t.created_at + make_interval(hours => {SLA_HOURS_SQL}))"
)
AI_SOLVED_SQL = "(r.status = 'resolved' AND r.outcome = 'resolved')"
PERIOD_SQL = "now() - make_interval(days => :days)"

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class ReportScope:
    team: str  # "all" | "it" | "hr"
    days: int

    @property
    def includes_hr(self) -> bool:
        return self.team in ("all", "hr")


def report_scope(
    team: str | None = Query(None, description="all | it | hr (HR users: hr only)"),
    days: int = Query(30, description="30, 90, 180 or 365"),
    user: User = Depends(require_roles("hr", "admin")),
) -> ReportScope:
    """Works out what the signed-in person may see. The role check is server-side."""
    if days not in ALLOWED_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"days must be one of {ALLOWED_DAYS}")
    chosen = (team or "").strip().lower() or None
    if chosen is not None and chosen not in TEAMS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"team must be one of {TEAMS}")
    if user.role == "hr":
        if chosen not in (None, "hr"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "HR can only see HR reports.")
        return ReportScope(team="hr", days=days)
    return ReportScope(team=chosen or "all", days=days)


def _rate(part: int, whole: int) -> float | None:
    """None when there is nothing to measure (shown as "—"), so an empty month never reads as 0%."""
    return round(part / whole, 4) if whole else None


# ---------- the figures ----------

def build_summary(db: Session, scope: ReportScope) -> dict:
    params = {"days": scope.days}
    tickets = db.execute(
        text(
            f"""SELECT count(*) AS total,
                       count(*) FILTER (WHERE t.status NOT IN ({FINISHED_SQL})) AS open,
                       count(*) FILTER (WHERE {OVERDUE_SQL}) AS overdue,
                       count(*) FILTER (WHERE t.status IN ({FINISHED_SQL})) AS resolved_by_staff
                  FROM tickets t
                 WHERE {TICKET_TEAM_SQL[scope.team]} AND t.created_at >= {PERIOD_SQL}"""
        ),
        params,
    ).mappings().first()
    runs = db.execute(
        text(
            f"""SELECT count(*) AS conversations,
                       count(*) FILTER (WHERE {AI_SOLVED_SQL}) AS solved_by_ai,
                       count(*) FILTER (WHERE r.status = 'escalated') AS escalated,
                       coalesce(sum(r.cost_usd), 0) AS cost_usd
                  FROM agent_runs r
                 WHERE {RUN_TEAM_SQL[scope.team]} AND r.created_at >= {PERIOD_SQL}"""
        ),
        params,
    ).mappings().first()
    rating = db.execute(
        text(
            f"""SELECT avg(f.rating) AS avg_rating, count(*) AS ratings
                  FROM feedback f JOIN agent_runs r ON r.id = f.run_id
                 WHERE {RUN_TEAM_SQL[scope.team]} AND r.created_at >= {PERIOD_SQL}"""
        ),
        params,
    ).mappings().first()

    leave = None
    if scope.includes_hr:
        row = db.execute(
            text(
                f"""SELECT count(*) AS total,
                           count(*) FILTER (WHERE status = 'pending') AS pending,
                           count(*) FILTER (WHERE status = 'approved') AS approved,
                           count(*) FILTER (WHERE status = 'rejected') AS rejected
                      FROM leave_requests WHERE created_at >= {PERIOD_SQL}"""
            ),
            params,
        ).mappings().first()
        leave = {k: int(row[k] or 0) for k in ("total", "pending", "approved", "rejected")}

    solved, escalated = int(runs["solved_by_ai"] or 0), int(runs["escalated"] or 0)
    return {
        "team": scope.team,
        "days": scope.days,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "conversations": int(runs["conversations"] or 0),
        "solved_by_ai": solved,
        "escalated_to_staff": escalated,
        "ai_solved_rate": _rate(solved, solved + escalated),
        "tickets_total": int(tickets["total"] or 0),
        "tickets_open": int(tickets["open"] or 0),
        "tickets_overdue": int(tickets["overdue"] or 0),
        "resolved_by_staff": int(tickets["resolved_by_staff"] or 0),
        "avg_rating": round(float(rating["avg_rating"]), 2) if rating["avg_rating"] is not None else None,
        "ratings_count": int(rating["ratings"] or 0),
        "ai_cost_usd": round(float(runs["cost_usd"] or 0), 4),
        "leave_requests": leave,
    }


def build_monthly(db: Session, scope: ReportScope) -> list[dict]:
    """One row per calendar month touched by the period (oldest first), empty months included."""
    params = {"days": scope.days}
    months = db.execute(
        text(
            f"""SELECT to_char(m, 'YYYY-MM') AS month
                  FROM generate_series(date_trunc('month', {PERIOD_SQL}), date_trunc('month', now()),
                                       interval '1 month') AS m"""
        ),
        params,
    ).scalars().all()
    out = {
        m: {
            "month": m, "conversations": 0, "solved_by_ai": 0, "escalated_to_staff": 0,
            "ai_solved_rate": None, "tickets_created": 0, "tickets_resolved": 0,
            "avg_rating": None, "ai_cost_usd": 0.0, "leave_requests": 0 if scope.includes_hr else None,
        }
        for m in months
    }

    for r in db.execute(
        text(
            f"""SELECT to_char(date_trunc('month', r.created_at), 'YYYY-MM') AS month,
                       count(*) AS conversations,
                       count(*) FILTER (WHERE {AI_SOLVED_SQL}) AS solved_by_ai,
                       count(*) FILTER (WHERE r.status = 'escalated') AS escalated,
                       coalesce(sum(r.cost_usd), 0) AS cost_usd
                  FROM agent_runs r
                 WHERE {RUN_TEAM_SQL[scope.team]} AND r.created_at >= {PERIOD_SQL}
                 GROUP BY 1"""
        ),
        params,
    ).mappings():
        if r["month"] in out:
            row = out[r["month"]]
            solved, esc = int(r["solved_by_ai"]), int(r["escalated"])
            row.update(
                conversations=int(r["conversations"]), solved_by_ai=solved, escalated_to_staff=esc,
                ai_solved_rate=_rate(solved, solved + esc), ai_cost_usd=round(float(r["cost_usd"]), 4),
            )

    for r in db.execute(
        text(
            f"""SELECT to_char(date_trunc('month', r.created_at), 'YYYY-MM') AS month, avg(f.rating) AS avg_rating
                  FROM feedback f JOIN agent_runs r ON r.id = f.run_id
                 WHERE {RUN_TEAM_SQL[scope.team]} AND r.created_at >= {PERIOD_SQL}
                 GROUP BY 1"""
        ),
        params,
    ).mappings():
        if r["month"] in out and r["avg_rating"] is not None:
            out[r["month"]]["avg_rating"] = round(float(r["avg_rating"]), 2)

    for r in db.execute(
        text(
            f"""SELECT to_char(date_trunc('month', t.created_at), 'YYYY-MM') AS month, count(*) AS n
                  FROM tickets t
                 WHERE {TICKET_TEAM_SQL[scope.team]} AND t.created_at >= {PERIOD_SQL}
                 GROUP BY 1"""
        ),
        params,
    ).mappings():
        if r["month"] in out:
            out[r["month"]]["tickets_created"] = int(r["n"])

    # Resolved per month = by the month it was resolved (tickets raised in the period).
    for r in db.execute(
        text(
            f"""SELECT to_char(date_trunc('month', t.resolved_at), 'YYYY-MM') AS month, count(*) AS n
                  FROM tickets t
                 WHERE {TICKET_TEAM_SQL[scope.team]} AND t.created_at >= {PERIOD_SQL}
                   AND t.status IN ({FINISHED_SQL}) AND t.resolved_at IS NOT NULL
                 GROUP BY 1"""
        ),
        params,
    ).mappings():
        if r["month"] in out:
            out[r["month"]]["tickets_resolved"] = int(r["n"])

    if scope.includes_hr:
        for r in db.execute(
            text(
                f"""SELECT to_char(date_trunc('month', created_at), 'YYYY-MM') AS month, count(*) AS n
                      FROM leave_requests WHERE created_at >= {PERIOD_SQL} GROUP BY 1"""
            ),
            params,
        ).mappings():
            if r["month"] in out:
                out[r["month"]]["leave_requests"] = int(r["n"])

    return [out[m] for m in months]


def build_breakdown(db: Session, scope: ReportScope) -> dict:
    params = {"days": scope.days}
    ticket_where = f"{TICKET_TEAM_SQL[scope.team]} AND t.created_at >= {PERIOD_SQL}"

    def counts(column: str) -> dict[str, int]:
        rows = db.execute(
            text(f"SELECT {column} AS k, count(*) AS n FROM tickets t WHERE {ticket_where} GROUP BY 1"), params
        ).mappings()
        return {r["k"]: int(r["n"]) for r in rows}

    by_status, by_priority, by_category = counts("t.status"), counts("t.priority"), counts("t.category")

    teams = ["it", "hr"] if scope.team == "all" else [scope.team]
    by_team = []
    for team in teams:
        t = db.execute(
            text(
                f"""SELECT count(*) AS tickets,
                           count(*) FILTER (WHERE t.status NOT IN ({FINISHED_SQL})) AS open,
                           count(*) FILTER (WHERE {OVERDUE_SQL}) AS overdue,
                           count(*) FILTER (WHERE t.status IN ({FINISHED_SQL})) AS resolved_by_staff
                      FROM tickets t WHERE {TICKET_TEAM_SQL[team]} AND t.created_at >= {PERIOD_SQL}"""
            ),
            params,
        ).mappings().first()
        r = db.execute(
            text(
                f"""SELECT count(*) AS conversations,
                           count(*) FILTER (WHERE {AI_SOLVED_SQL}) AS solved_by_ai,
                           count(*) FILTER (WHERE r.status = 'escalated') AS escalated
                      FROM agent_runs r WHERE {RUN_TEAM_SQL[team]} AND r.created_at >= {PERIOD_SQL}"""
            ),
            params,
        ).mappings().first()
        solved, esc = int(r["solved_by_ai"] or 0), int(r["escalated"] or 0)
        by_team.append({
            "team": TEAM_LABEL[team], "conversations": int(r["conversations"] or 0), "solved_by_ai": solved,
            "escalated_to_staff": esc, "ai_solved_rate": _rate(solved, solved + esc),
            "tickets": int(t["tickets"] or 0), "open": int(t["open"] or 0), "overdue": int(t["overdue"] or 0),
            "resolved_by_staff": int(t["resolved_by_staff"] or 0),
        })

    return {
        "team": scope.team,
        "days": scope.days,
        "by_team": by_team,
        "by_status": [{"status": s, "count": by_status.get(s, 0)} for s in TICKET_STATUSES],
        "by_priority": [{"priority": p, "count": by_priority.get(p, 0)} for p in TICKET_PRIORITIES],
        "by_category": [{"category": c, "count": n} for c, n in sorted(by_category.items())],
    }


def ticket_rows(db: Session, scope: ReportScope) -> list[dict]:
    """The tickets behind the figures, for the export. No employee names (not needed for a report)."""
    rows = db.execute(
        text(
            f"""SELECT t.number, t.created_at, t.category, t.priority, t.status, t.resolved_at,
                       {OVERDUE_SQL} AS overdue, t.summary
                  FROM tickets t
                 WHERE {TICKET_TEAM_SQL[scope.team]} AND t.created_at >= {PERIOD_SQL}
                 ORDER BY t.created_at DESC"""
        ),
        {"days": scope.days},
    ).mappings().all()
    return [dict(r) for r in rows]


# ---------- export helpers ----------

def safe_cell(value):
    """Neutralises spreadsheet formula injection: text starting with = + - @ (or tab / CR) gets a
    leading apostrophe so Excel / Sheets / LibreOffice show it as text instead of running it.
    Numbers, dates and None are returned unchanged."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def _fmt(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "yes" if value else "no"
    if value is None:
        return ""
    return value


def build_sections(db: Session, scope: ReportScope) -> list[tuple[str, list[str], list[list]]]:
    """The whole report as (title, header, rows) tables, shared by the CSV and Excel exports."""
    s = build_summary(db, scope)
    summary_rows = [
        ["Team", TEAM_LABEL[scope.team]],
        ["Period", f"Last {scope.days} days"],
        ["Generated", s["generated_at"]],
        ["AI conversations", s["conversations"]],
        ["Solved by AI", s["solved_by_ai"]],
        ["Escalated to staff (ticket raised)", s["escalated_to_staff"]],
        ["AI-solved rate", s["ai_solved_rate"]],
        ["Tickets raised", s["tickets_total"]],
        ["Tickets resolved by staff", s["resolved_by_staff"]],
        ["Tickets still open", s["tickets_open"]],
        ["Tickets overdue", s["tickets_overdue"]],
        ["Average rating (1-5)", s["avg_rating"]],
        ["Ratings given", s["ratings_count"]],
        ["AI cost (USD)", s["ai_cost_usd"]],
    ]
    if s["leave_requests"] is not None:
        lv = s["leave_requests"]
        summary_rows += [
            ["Leave requests", lv["total"]], ["Leave pending", lv["pending"]],
            ["Leave approved", lv["approved"]], ["Leave rejected", lv["rejected"]],
        ]

    monthly = build_monthly(db, scope)
    monthly_header = ["Month", "AI conversations", "Solved by AI", "Escalated to staff", "AI-solved rate",
                      "Tickets raised", "Tickets resolved", "Average rating", "AI cost (USD)"]
    if scope.includes_hr:
        monthly_header.append("Leave requests")
    monthly_rows = []
    for m in monthly:
        row = [m["month"], m["conversations"], m["solved_by_ai"], m["escalated_to_staff"], m["ai_solved_rate"],
               m["tickets_created"], m["tickets_resolved"], m["avg_rating"], m["ai_cost_usd"]]
        if scope.includes_hr:
            row.append(m["leave_requests"])
        monthly_rows.append(row)

    b = build_breakdown(db, scope)
    breakdown_rows = (
        [["Team", t["team"], t["tickets"]] for t in b["by_team"]]
        + [["Status", x["status"], x["count"]] for x in b["by_status"]]
        + [["Priority", x["priority"], x["count"]] for x in b["by_priority"]]
        + [["Category", x["category"], x["count"]] for x in b["by_category"]]
    )

    tickets = [
        [t["number"], t["created_at"], t["category"], t["priority"], t["status"], bool(t["overdue"]),
         t["resolved_at"], t["summary"]]
        for t in ticket_rows(db, scope)
    ]

    return [
        ("Summary", ["Measure", "Value"], summary_rows),
        ("Monthly", monthly_header, monthly_rows),
        ("Breakdown", ["Grouped by", "Value", "Tickets"], breakdown_rows),
        ("Tickets", ["Number", "Raised", "Category", "Priority", "Status", "Overdue", "Resolved", "Summary"], tickets),
    ]


def _filename(scope: ReportScope, ext: str) -> str:
    return f"helpdesk-report-{scope.team}-{scope.days}d-{date.today().isoformat()}.{ext}"


def render_csv(sections) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    for i, (title, header, rows) in enumerate(sections):
        if i:
            writer.writerow([])
        writer.writerow([title])
        writer.writerow([safe_cell(h) for h in header])
        for row in rows:
            writer.writerow([safe_cell(_fmt(v)) for v in row])
    return buf.getvalue()


def render_xlsx(sections) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font

    def xl(value):
        # Control characters (possible in typed ticket text) are not allowed in .xlsx cells.
        value = safe_cell(_fmt(value))
        return ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value

    wb = Workbook()
    wb.remove(wb.active)
    for title, header, rows in sections:
        ws = wb.create_sheet(title=title)
        ws.append([xl(h) for h in header])
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for row in rows:
            ws.append([xl(v) for v in row])
        for col in ws.columns:
            width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
            ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------- endpoints ----------

@router.get("/summary")
def summary(scope: ReportScope = Depends(report_scope), db: Session = Depends(get_db)):
    return build_summary(db, scope)


@router.get("/monthly")
def monthly(scope: ReportScope = Depends(report_scope), db: Session = Depends(get_db)):
    return {"team": scope.team, "days": scope.days, "months": build_monthly(db, scope)}


@router.get("/breakdown")
def breakdown(scope: ReportScope = Depends(report_scope), db: Session = Depends(get_db)):
    return build_breakdown(db, scope)


@router.get("/export.csv")
def export_csv(scope: ReportScope = Depends(report_scope), db: Session = Depends(get_db)):
    # utf-8 with BOM so Excel opens accented names correctly.
    body = render_csv(build_sections(db, scope)).encode("utf-8-sig")
    return Response(
        content=body, media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{_filename(scope, "csv")}"'},
    )


@router.get("/export.xlsx")
def export_xlsx(scope: ReportScope = Depends(report_scope), db: Session = Depends(get_db)):
    return Response(
        content=render_xlsx(build_sections(db, scope)),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{_filename(scope, "xlsx")}"'},
    )
