"""The audit log in plain words: what each entry says on the Audit Log page and the admin Overview.

Who (actor_name / actor_role), the area (category) and what it was done to (target_label) are
saved with the entry (migration 0021). This turns the action + those + the entry's detail into one
short sentence, without the subject ("Approved Emma Employee's annual leave…"), because the page
shows who did it in its own column. Built when read, so wording can improve for old entries too.

Never shown: the words of a message the AI assistant blocked (`detail.query`), and anything a
ticket note says unless the system wrote it (routers/tickets.py `_AUDIT_NOTE_TYPES`).
"""
from datetime import date

CATEGORIES = {
    "sign_in": "Security",
    "passwords": "Passwords",
    "tickets": "Tickets",
    "leave": "Leave & pay",
    "access": "Access requests",
    "people": "People",
    "policies": "Policies",
    "other": "Other",
}

ROLE_LABEL = {"employee": "Employee", "manager": "Manager", "it_support": "IT support", "hr": "HR", "admin": "Admin"}

FIELD_LABEL = {"name": "name", "email": "work email", "role": "role", "department": "department",
               "title": "job title", "personal_email": "personal email (for password resets)", "manager_id": "manager"}

# detail keys never shown on the page (private words, or internal ids already shown another way)
HIDDEN_DETAIL = {"query", "note", "reset_id", "previous", "released_hr_cases", "changes", "changed",
                 "justification", "comment", "reason", "name", "role",
                 # already said in the sentence, "Affected", "Where" or "Why"
                 "leave_type", "start_date", "end_date", "days", "month", "system", "access_level",
                 "account", "sent_to", "title", "dept", "via", "department", "page", "ticket", "blocked",
                 "minutes", "target", "set", "wrong_codes", "failures", "released_tickets", "mode", "team"}

_SIGN_IN_FAILED = {
    "wrong_password": "Sign-in failed: wrong password",
    "unknown_account": "Sign-in failed: no account with this email",
    "deactivated": "Sign-in refused: the account is deactivated",
    "temporary_password_expired": "Sign-in refused: the temporary password had expired",
}

_GUARD = {
    "prompt_injection": "a message that tried to override its instructions",
    "bulk_personal_data": "a request for many people's private data",
    "cross_user_data": "a request for someone else's private data",
}

_TICKET = {
    "created": "Raised ticket {n}",
    "assigned": "Assigned ticket {n}",
    "status_change": "Changed the status of ticket {n}",
    "resolved": "Resolved ticket {n}",
    "reopened": "Reopened ticket {n}",
    "priority_change": "Changed the priority of ticket {n}",
    "deadline_extended": "Extended the deadline of ticket {n}",
    "escalated": "Told the admins that ticket {n} is overdue",
    "follower_added": "Added a follower to ticket {n}",
    "follower_removed": "Removed a follower from ticket {n}",
    "message": "Replied on ticket {n}",
    "question": "Asked the employee a question on ticket {n}",
    "employee_reply": "Replied on their ticket {n}",
    "note": "Added a staff note to ticket {n}",
    "internal_note": "Added a staff note to ticket {n}",
    "consult_asked": "Asked another team for help on ticket {n}",
    "consult_answered": "Answered a question from the team on ticket {n}",
    "attachment_removed": "Removed a file from ticket {n}",
    "ai_help": "Asked the Staff Assistant for help with ticket {n}",
}

# Routine sign-in activity: still recorded (security), but not shown in the Audit Log, its counts or the
# admin Overview, where it drowned out what people actually did (operator, 2026-11-29). The API
# returns it only when asked (`routine=true`).
ROUTINE_ACTIONS = ("signed_in", "signed_out", "sign_in_failed")

# A short name for each kind of event: the coloured badge on the Audit Log page.
EVENT_LABEL = {
    "signed_in": "Signed in", "signed_out": "Signed out", "sign_in_failed": "Sign-in failed",
    "login_locked": "Sign-in blocked", "change_password": "Password changed",
    "guard_blocked": "Private data protected",
    "reset_password": "Password reset", "password_reset_code_sent": "Reset code sent",
    "password_reset_done": "Password reset", "password_reset_it_help": "Asked IT to help sign in",
    "password_reset_code_resent": "New reset code", "password_reset_declined": "Reset not wanted",
    "password_reset_cancelled": "Reset cancelled", "password_reset_wrong_code": "Wrong reset code",
    "password_reset_blocked": "Reset blocked", "password_reset_no_personal_email": "Reset handed to IT",
    "password_reset_email_failed": "Reset email failed", "set_personal_email": "Personal email changed",
    "unlock_account": "Account unlocked",
    "apply_leave": "Leave requested", "leave_request_approved": "Leave approved", "leave_approved": "Leave approved",
    "leave_request_rejected": "Leave declined", "leave_request_undo": "Leave decision undone",
    "view_payslip": "Payslip viewed",
    "request_access": "Access requested", "request_access_resubmitted": "Access asked again",
    "approval_approved": "Access granted", "approval_rejected": "Access not granted",
    "user_created": "Person added", "user_updated": "Person updated", "user_deactivated": "Person deactivated",
    "user_reactivated": "Person reactivated",
    "policy_added": "Policy added", "policy_updated": "Policy updated", "policy_removed": "Policy removed",
    "staff_assistant_used": "Staff Assistant used",
    "ticket_created": "Ticket raised", "ticket_assigned": "Ticket assigned", "ticket_status_change": "Status changed",
    "ticket_resolved": "Ticket resolved", "ticket_reopened": "Ticket reopened", "ticket_priority_change": "Priority changed",
    "ticket_deadline_extended": "Deadline extended", "ticket_escalated": "Overdue ticket escalated",
    "ticket_follower_added": "Follower added",
    "ticket_follower_removed": "Follower removed", "ticket_message": "Replied to employee",
    "ticket_question": "Asked the employee", "ticket_employee_reply": "Employee replied",
    "ticket_note": "Staff note", "ticket_internal_note": "Staff note", "ticket_consult_asked": "Asked for help",
    "ticket_consult_answered": "Help given", "ticket_attachment_removed": "File removed",
    "ticket_ai_help": "AI help on a ticket",
}

# What an entry was done to, in words.
TARGET_LABEL = {"user": "Person", "ticket": "Ticket", "approval": "Access request", "leave_request": "Leave request",
                "payslip": "Payslip", "policy": "Policy", "message": "Chat message", "staff_assistant": "Staff Assistant",
                "hr_case": "HR case"}


def event_label(action: str) -> str:
    return EVENT_LABEL.get(action) or action.replace("_", " ").capitalize()


def target_type_label(target_type: str | None) -> str:
    return TARGET_LABEL.get(target_type or "", (target_type or "").replace("_", " ").capitalize() or "—")


_DANGER = {"sign_in_failed", "login_locked", "guard_blocked", "password_reset_blocked", "user_deactivated",
           "approval_rejected", "leave_request_rejected", "policy_removed"}
_SUCCESS = {"approval_approved", "leave_request_approved", "leave_approved", "ticket_resolved", "user_created",
            "user_reactivated", "reset_password", "policy_added"}
# Hand-overs and edits (blue): who works on it, or what changed.
_INFO = {"ticket_assigned", "ticket_status_change", "ticket_priority_change", "ticket_deadline_extended", "ticket_escalated",
         "ticket_consult_asked", "ticket_consult_answered", "ticket_reopened", "user_updated", "policy_updated",
         "leave_request_undo", "request_access_resubmitted", "password_reset_done", "unlock_account",
         "change_password", "set_personal_email"}


def _plural(n, word: str) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return word + "s"
    return f"{n:g} {word}" + ("" if n == 1 else "s")


def _month(value: str | None) -> str:
    try:
        return date.fromisoformat(f"{value}-01").strftime("%B %Y")
    except (TypeError, ValueError):
        return value or "a month"


def _dates(start: str | None, end: str | None) -> str:
    try:
        s, e = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError):
        return ""
    if s == e:
        return f"{s.day} {s:%b %Y}"
    return f"{s.day} {s:%b} – {e.day} {e:%b %Y}"


def _possessive(target: str | None, actor: str | None) -> str:
    """"their" when someone acts on their own account, else "Emma Employee's"."""
    if not target or target == actor:
        return "their"
    return f"{target}'s"


def describe(action: str, actor_name: str | None, target_label: str | None, detail: dict | None) -> dict:
    """{text, note, tone}: the sentence, an optional second line, and success / danger / neutral."""
    d = detail or {}
    t = target_label
    note = None
    text = None

    if action == "signed_in":
        text = "Signed in" + (" with a temporary password" if d.get("with_temporary_password") else "")
    elif action == "signed_out":
        text = "Signed out"
    elif action == "sign_in_failed":
        text = _SIGN_IN_FAILED.get(d.get("reason"), "Sign-in failed")
        note = f"Email typed: {d['email']}" if d.get("email") else None
    elif action == "login_locked":
        minutes = d.get("minutes", 15)
        if d.get("blocked") == "device":
            text = f"Sign-ins from one computer blocked for {minutes} minutes after {d.get('failures')} failed attempts"
        else:
            text = f"Sign-in blocked for {minutes} minutes after {d.get('failures')} wrong passwords"
        note = f"Account: {d['email']}" if d.get("email") else None
    elif action == "change_password":
        text = "Changed their password"
    elif action == "guard_blocked":
        reason = _GUARD.get(d.get("reason"))
        if d.get("reason") == "cross_user_data" and d.get("target"):
            reason = f"a request for {d['target']}'s private data"
        text = f"The AI assistant blocked {reason or 'a request for private data'}"

    elif action == "reset_password":
        account = d.get("account") or "an account"
        if d.get("via") == "email_code" and not d.get("account"):
            text = "Reset their password (code confirmed by email)"
        elif d.get("via") == "email_code":
            text = f"Reset their {account} password (code confirmed by email)"
        else:
            text = f"Reset {_possessive(t, actor_name)} {account} password"
            note = "Identity confirmed by IT support" + (f" · ticket {d['ticket']}" if d.get("ticket") else "")
    elif action == "password_reset_code_sent":
        text = f"Was sent a code to reset their {d.get('account') or _sign_in_account(d)} password"
        note = f"Sent to their {d['sent_to']}" if d.get("sent_to") else None
    elif action == "password_reset_done":
        text = "Reset their HelpDesk password with a code sent to their work email"
    elif action == "password_reset_it_help":
        text = "Asked IT support to help them sign in: they can't open their work email"
        note = f"Ticket {d['ticket']}" if d.get("ticket") else None
    elif action == "password_reset_code_resent":
        text = f"Asked for a new code for their {d.get('account', 'account')} password"
    elif action == "password_reset_declined":
        text = f"Chose not to reset their {d.get('account', 'account')} password"
    elif action == "password_reset_cancelled":
        text = f"Cancelled resetting their {d.get('account', 'account')} password"
    elif action == "password_reset_wrong_code":
        text = f"Typed a wrong reset code for their {d.get('account') or _sign_in_account(d)} password"
        left = d.get("tries_left")
        note = f"{left} {'try' if left == 1 else 'tries'} left" if left is not None else None
    elif action == "password_reset_blocked":
        text = f"Password reset blocked after {d.get('wrong_codes', 3)} wrong codes; IT support takes over"
    elif action == "password_reset_no_personal_email":
        text = "Password reset handed to IT support: no personal email on file"
    elif action == "password_reset_email_failed" and d.get("page") == "sign-in page":
        text = "The code email for their HelpDesk password couldn't be sent"
    elif action == "password_reset_email_failed":
        text = "Password reset handed to IT support: the code email couldn't be sent"
    elif action == "set_personal_email":
        text = f"{'Set' if d.get('set') else 'Removed'} {_possessive(t, actor_name)} personal email for password resets"
    elif action == "unlock_account":
        text = "Unlocked their account"

    elif action == "apply_leave":
        text = f"Applied for {_plural(d.get('days'), 'day')} of {d.get('leave_type', '')} leave".replace("  ", " ")
        note = _dates(d.get("start_date"), d.get("end_date")) or None
    elif action in ("leave_request_approved", "leave_approved"):
        text = f"Approved {t or 'a leave request'}"
    elif action == "leave_request_rejected":
        text = f"Turned down {t or 'a leave request'}"
    elif action == "leave_request_undo":
        text = f"Undid the decision on {t or 'a leave request'}"
    elif action == "view_payslip":
        text = f"Viewed their payslip for {_month(d.get('month'))}"

    elif action == "request_access":
        text = f"Asked for {d.get('access_level', '')} access to {d.get('system', 'a system')}".replace("  ", " ")
    elif action == "request_access_resubmitted":
        text = f"Asked again for {d.get('access_level', '')} access to {d.get('system', 'a system')}".replace("  ", " ")
        note = f"Attempt {d['attempt']}" if d.get("attempt") else None
    elif action == "approval_approved":
        text = f"Approved {t or 'an access request'}"
    elif action == "approval_rejected":
        text = f"Turned down {t or 'an access request'}"

    elif action == "user_created":
        role = ROLE_LABEL.get(d.get("role"), d.get("role") or "")
        text = f"Added {d.get('name') or t or 'a person'}" + (f" ({role}, {d['department']})" if role and d.get("department") else "")
    elif action == "user_updated":
        fields = [FIELD_LABEL.get(c, c.replace("_", " ")) for c in d.get("changed") or []]
        who = d.get("name") or t or "a person"
        text = f"Changed {who}'s " + (" and ".join([", ".join(fields[:-1]), fields[-1]]) if len(fields) > 1 else fields[0]) \
            if fields else f"Updated {who}'s details"
        rows = changes(action, d)
        if len(rows) == 1:
            note = f"{rows[0]['before']} → {rows[0]['after']}"
        elif not rows and d.get("role"):
            old, _, new = str(d["role"]).partition(" -> ")
            note = f"Role: {ROLE_LABEL.get(old, old)} → {ROLE_LABEL.get(new, new)}"
    elif action == "user_deactivated":
        text = f"Deactivated {d.get('name') or t or 'a person'}"
        released = len(d.get("released_tickets") or [])
        note = f"{_plural(released, 'open ticket')} went back to the team queue" if released else None
    elif action == "user_reactivated":
        text = f"Reactivated {d.get('name') or t or 'a person'}"

    elif action in ("policy_added", "policy_updated", "policy_removed"):
        dept = f"{d['dept']} " if d.get("dept") else ""
        title = d.get("title") or t or "a policy"
        verb = {"policy_added": "Added", "policy_updated": "Updated", "policy_removed": "Removed"}[action]
        text = f"{verb} the {dept}policy “{title}”"
        if action == "policy_updated":
            note = "Replaced the text" if d.get("mode") == "replace" else "Added an update to it"

    elif action == "staff_assistant_used":
        text = f"Asked the Staff Assistant a question ({d.get('team', 'their team')})"

    elif action.startswith("ticket_"):
        number, _, title = (t or "").partition(" · ")
        text = _TICKET.get(action[7:], "Updated ticket {n}").format(n=number or "(removed)")
        note = d.get("note") or (f"“{title}”" if title else None)

    if text is None:  # an action this file doesn't know yet: still readable
        text = action.replace("_", " ").capitalize() + (f": {t}" if t else "")

    tone = "danger" if action in _DANGER else "success" if action in _SUCCESS else \
        "info" if action in _INFO else "neutral"
    return {"text": text, "note": note, "tone": tone}


# ------------------------------------------------------------------ the five questions (Details)

def _sign_in_account(d: dict) -> str:
    """Entries from "Forgot password?" on the sign-in page are about the HelpDesk password."""
    return "HelpDesk" if d.get("page") == "sign-in page" else "account"


# Where each kind of action happens in the app.
_WHERE = {
    "signed_in": "Sign-in page", "signed_out": "Sign out button", "sign_in_failed": "Sign-in page",
    "login_locked": "Sign-in page", "change_password": "Change password page",
    "guard_blocked": "AI assistant chat (stopped by the privacy check)",
    "set_personal_email": "Password Resets page", "unlock_account": "AI assistant chat",
    "apply_leave": "AI assistant chat", "view_payslip": "AI assistant chat",
    "leave_request_approved": "HR Dashboard", "leave_request_rejected": "HR Dashboard",
    "leave_approved": "HR Dashboard", "leave_request_undo": "HR Dashboard",
    "request_access": "AI assistant chat", "request_access_resubmitted": "My requests page",
    "approval_approved": "Approvals page", "approval_rejected": "Approvals page",
    "user_created": "People page", "user_updated": "People page",
    "user_deactivated": "People page", "user_reactivated": "People page",
    "policy_added": "Company Policies page", "policy_updated": "Company Policies page",
    "policy_removed": "Company Policies page", "ticket_created": "AI assistant chat",
    "staff_assistant_used": "Staff Assistant page",
}


def where(action: str, actor_name: str | None, actor_id: str | None, target_label: str | None, detail: dict | None) -> str:
    d = detail or {}
    if d.get("page") == "sign-in page" or (action == "ticket_created" and "sign-in page" in str(d.get("note"))):
        return "Sign-in page (Forgot password?)"
    if action == "ticket_created" and "with the form" in str(d.get("note")):
        return "Tickets page, Raise a ticket form"
    if action.startswith("password_reset"):
        return "AI assistant chat"
    if action == "reset_password":
        if d.get("via") == "email_code":
            return "AI assistant chat"
        return f"Tickets page, ticket {d['ticket']}" if d.get("ticket") else f"{d.get('page') or 'Password Resets'} page"
    if action.startswith("ticket_") and action != "ticket_created":
        number = (target_label or "").split(" · ")[0]
        if not actor_id:
            return f"Automatic, on ticket {number}" if number else "Automatic"
        return f"Tickets page, ticket {number}" if number else "Tickets page"
    return _WHERE.get(action, "HelpDesk")


_SIGN_IN_WHY = {
    "wrong_password": "The password typed was wrong.",
    "unknown_account": "No account uses the email that was typed.",
    "deactivated": "The account is deactivated.",
    "temporary_password_expired": "The temporary password was more than 15 minutes old.",
}


def why(action: str, detail: dict | None) -> str | None:
    """The reason given or the cause, when there is one. Private reasons are never shown."""
    d = detail or {}
    if action == "sign_in_failed":
        return _SIGN_IN_WHY.get(d.get("reason"))
    if action == "login_locked":
        return f"{d.get('failures')} failed sign-ins within {d.get('minutes', 15)} minutes."
    if action == "guard_blocked":
        if d.get("reason") == "cross_user_data" and d.get("target"):
            return f"It was a request for {d['target']}'s private data."
        if d.get("reason") in _GUARD:
            return f"It was {_GUARD[d['reason']]}."
        return f"It asked for {d['reason']}." if isinstance(d.get("reason"), str) else None
    if action in ("request_access", "request_access_resubmitted"):
        return d.get("justification")
    if action in ("approval_approved", "approval_rejected", "leave_request_approved", "leave_request_rejected",
                  "leave_approved"):
        return d.get("comment") or "No comment was given."
    if action == "apply_leave":
        return "The reason was given to HR and is kept with the leave request, not here."
    if action == "ticket_deadline_extended" and "Reason: " in str(d.get("note")):
        return str(d["note"]).split("Reason: ", 1)[1]
    if action == "ticket_assigned" and "fewest open tickets" in str(d.get("note")):
        return "They had the fewest open tickets in the team."
    if action == "password_reset_blocked":
        return f"{d.get('wrong_codes', 3)} wrong codes in a row."
    if action == "password_reset_it_help":
        return "They said they can't open their work email to get the code."
    if action == "password_reset_email_failed" and d.get("page") == "sign-in page":
        return "The email server didn't accept the email. The person can ask for a new code, or ask IT support."
    # Older entries, from the chat's code-verified reset (removed 2026-11-27): kept readable.
    if action in ("password_reset_no_personal_email", "password_reset_email_failed"):
        return "The assistant couldn't check it was really them, so a person has to."
    if action == "user_deactivated":
        released = len(d.get("released_tickets") or [])
        return f"Not asked for. {released} open ticket(s) went back to the team queue." if released else None
    return None


def changes(action: str, detail: dict | None) -> list[dict]:
    """Before → after rows (people changes). Older entries only know which fields changed."""
    d = detail or {}
    if action != "user_updated":
        return []
    rows = []
    for field, pair in (d.get("changes") or {}).items():
        before, after = (pair + [None, None])[:2] if isinstance(pair, list) else (None, pair)
        if field == "role":
            before, after = ROLE_LABEL.get(before, before), ROLE_LABEL.get(after, after)
        rows.append({"field": FIELD_LABEL.get(field, field).capitalize(),
                     "before": before if before not in (None, "") else "(empty)",
                     "after": after if after not in (None, "") else "(empty)"})
    return rows


def changes_missing(action: str, detail: dict | None) -> str | None:
    """Says so when a change's old and new values weren't kept (people changes before 27 Nov 2026,
    and a personal email, which is private)."""
    d = detail or {}
    if action != "user_updated":
        return None
    missing = [FIELD_LABEL.get(f, f) for f in d.get("changed") or [] if f not in (d.get("changes") or {})]
    if not missing:
        return None
    private = [m for m in missing if m.startswith("personal email")]
    old = [m for m in missing if not m.startswith("personal email")]
    parts = []
    if old:
        parts.append(f"The old and new {', '.join(old)} weren't recorded (changes before 27 Nov 2026 kept only which field changed).")
    if private:
        parts.append("The personal email itself is private, so only the fact that it changed is kept.")
    return " ".join(parts)


def visible_detail(detail: dict | None) -> dict:
    """The entry's detail for the "Details" view, without private words or internal ids."""
    return {k: v for k, v in (detail or {}).items() if k not in HIDDEN_DETAIL and v not in (None, "", [], {})}


# Labels for anything else an entry knows (shown under "More facts").
_FACT_LABEL = {
    "account": "Account", "system": "System", "access_level": "Access level", "via": "How",
    "email": "Email typed", "sent_to": "Code sent to", "attempt": "Attempt", "department": "Department",
    "leave_type": "Leave type", "start_date": "From", "end_date": "To", "days": "Days", "month": "Month",
    "dept": "Team", "title": "Title", "mode": "How", "version": "Version", "from_version": "From version",
    "source": "From file", "priority": "Priority", "category": "Category", "ticket": "Ticket",
    "tries_left": "Tries left", "wrong_codes": "Wrong codes", "failures": "Failed attempts",
    "minutes": "Blocked for (minutes)", "blocked": "Blocked by", "ip": "Computer",
    "with_temporary_password": "With a temporary password", "identity_confirmed": "Identity confirmed",
    "page": "Done on", "temporary_password_expires_at": "Temporary password valid until",
    "must_change_at_next_login": "Must choose a new password at sign-in",
    "released_tickets": "Tickets back to the queue", "requests_moved": "Waiting requests moved", "reports_to": "Reports to", "target": "About", "valid_minutes": "Code valid (minutes)",
    "set": "Set",
}


def _fact_value(value) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) if all(not isinstance(v, (dict, list)) for v in value) else str(len(value))
    if isinstance(value, str) and len(value) >= 19 and value[4] == "-" and value[10] == "T":
        try:
            from datetime import datetime
            moment = datetime.fromisoformat(value)
            return f"{moment.day} {moment:%b %Y, %H:%M}"
        except ValueError:
            return value
    return str(value).replace("_", " ") if isinstance(value, str) and " " not in value else str(value)


def more_facts(detail: dict | None) -> list[list[str]]:
    """[label, value] for what the entry knows beyond who / what / when / where / why."""
    return [[_FACT_LABEL.get(k, k.replace("_", " ").capitalize()), _fact_value(v)]
            for k, v in visible_detail(detail).items()]
