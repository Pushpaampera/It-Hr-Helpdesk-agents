"""POST/GET /api/conversations (create/list) and GET /api/conversations/{id} (detail +
messages). A conversation row must exist before `app/agents/runs_store.py::save_message` can
attach a message to it, so this router owns conversation creation.

Each person keeps only their KEEP_CHATS most recent chats: starting a new one removes the oldest.
Removing a chat deletes its messages only; the AI run records behind it stay (migration 0020), so
Costs, Reports, Analytics, tickets and approvals are untouched. A chat still waiting on something
(an approval, a reset code, a yes/no or leave step) is never removed."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agents.runs_store import DEFAULT_CHAT_TITLE
from app.db import get_db
from app.deps import ensure_self_or_roles, get_current_user
from app.models.user import User

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


KEEP_CHATS = 10

# A chat's last activity: its newest message, or when it was started if it has none yet.
LAST_ACTIVITY = "COALESCE((SELECT max(m.created_at) FROM messages m WHERE m.conversation_id = c.id), c.created_at)"

# Runs that are still going or paused waiting on someone: their chat must not be removed.
OPEN_RUN_STATUSES = ("running", "awaiting_approval", "awaiting_user_confirmation")


def _remove_old_chats(db: Session, user_id: str) -> None:
    """Deletes this person's chats beyond the KEEP_CHATS most recent (messages go with them)."""
    db.execute(
        text(
            f"""DELETE FROM conversations
                 WHERE id IN (SELECT c.id FROM conversations c WHERE c.user_id = :uid
                               ORDER BY {LAST_ACTIVITY} DESC, c.created_at DESC
                               OFFSET :keep)
                   AND NOT EXISTS (SELECT 1 FROM agent_runs r
                                    WHERE r.conversation_id = conversations.id
                                      AND r.status = ANY(:open))"""
        ),
        {"uid": user_id, "keep": KEEP_CHATS, "open": list(OPEN_RUN_STATUSES)},
    )


class CreateConversationRequest(BaseModel):
    title: str | None = None


@router.post("")
def create_conversation(
    req: CreateConversationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(
        text(
            """INSERT INTO conversations (user_id, title) VALUES (:uid, :title)
               RETURNING id, user_id, title, status, created_at"""
        ),
        {"uid": str(current_user.id), "title": req.title or DEFAULT_CHAT_TITLE},
    ).mappings().first()
    _remove_old_chats(db, str(current_user.id))
    db.commit()
    return dict(row)


@router.get("")
def list_conversations(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The caller's own chats, most recently active first, at most KEEP_CHATS (older ones are
    removed when the next chat starts). `last_reply` is the assistant's latest message (the
    Overview's preview); chats from before replies were saved have none. `has_ticket` marks a
    chat that ended in a support ticket (the Overview shows those once, as the ticket). `work_help`: staff got help with their work
    (a ticket or an employee's problem) in this chat."""
    rows = db.execute(
        text(
            f"""SELECT c.id, c.title, c.status, c.created_at,
                   {LAST_ACTIVITY} AS last_activity_at,
                   (SELECT m.content FROM messages m WHERE m.conversation_id = c.id
                    ORDER BY m.created_at DESC LIMIT 1) AS last_message,
                   (SELECT m.content FROM messages m WHERE m.conversation_id = c.id AND m.role = 'assistant'
                    ORDER BY m.created_at DESC LIMIT 1) AS last_reply,
                   (SELECT count(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count,
                   EXISTS (SELECT 1 FROM tickets t JOIN agent_runs r ON r.id = t.run_id
                            WHERE r.conversation_id = c.id) AS has_ticket,
                   EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id
                            AND m.routed_to LIKE 'STAFF\\_%') AS work_help
               FROM conversations c WHERE c.user_id = :uid
              ORDER BY last_activity_at DESC, c.created_at DESC
              LIMIT :keep"""
        ),
        {"uid": str(current_user.id), "keep": KEEP_CHATS},
    ).mappings().all()
    return [dict(row) for row in rows]


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    conv = db.execute(
        text("SELECT id, user_id, title, status, created_at FROM conversations WHERE id = :id"),
        {"id": conversation_id},
    ).mappings().first()
    if not conv:
        raise HTTPException(404, "Conversation not found")
    ensure_self_or_roles(current_user, conv["user_id"], "hr", "admin")

    messages = db.execute(
        text(
            """SELECT id, role, content, routed_to, confidence, sources, run_id, created_at
               FROM messages WHERE conversation_id = :id ORDER BY created_at"""
        ),
        {"id": conversation_id},
    ).mappings().all()
    return {"conversation": dict(conv), "messages": [dict(m) for m in messages]}
