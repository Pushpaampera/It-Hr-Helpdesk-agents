"""Managing company policies: the help articles the AI assistant answers from
(`knowledge_articles` + their searchable `kb_chunks`).

Who can do what (enforced here and in routers/kb.py, on the server):
  * HR see, add, update and remove HR policies only; IT support IT policies only; admins both.
    The other team's policies don't exist for them (not listed, 404 when opened, 403 in search);
  * employees can't use any of this (they learn policies through the assistant).

Saving a policy splits it into sections and indexes it for search straight away, so the assistant
uses the new text on the very next question. Every change keeps the earlier version
(`knowledge_article_versions`), is written to the audit log, and can tell everyone through the
notification bell. A removed policy is hidden from the page and from the assistant, but kept.
"""
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from xml.etree import ElementTree

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db, get_engine
from app.deps import require_roles
from app.mock_apis import log_action
from app.models.user import User
from app.notify import notify
from app.rag.chunker import chunk_article
from app.rag.embedder import embed_texts
from app.rag.retriever import _vector_literal

router = APIRouter(prefix="/api/kb", tags=["policies"])

STAFF_ROLES = ("hr", "it_support", "admin")
TEAM_OF_ROLE = {"hr": "HR", "it_support": "IT"}
DEPARTMENTS = ("IT", "HR")

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 100_000
MAX_PDF_PAGES = 300
MAX_DOCX_XML_BYTES = 50 * 1024 * 1024
WRITTEN_IN_APP = "Written in HelpDesk"

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
PolicyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=MAX_TEXT_CHARS)]
SourceName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]

_staff = require_roles(*STAFF_ROLES)


def visible_departments(user: User) -> list[str]:
    """Whose policies this person may see through /api/kb (list, read, search, versions): HR only
    HR policies, IT support only IT policies. Admins see both. Employees have no Company Policies
    page and reach policies only through the assistant, which searches the knowledge base itself."""
    team = TEAM_OF_ROLE.get(user.role)
    return [team] if team else list(DEPARTMENTS)


def managed_departments(user: User) -> list[str]:
    if user.role == "admin":
        return list(DEPARTMENTS)
    team = TEAM_OF_ROLE.get(user.role)
    return [team] if team else []


def _require_can_manage(user: User, dept: str) -> None:
    if dept not in visible_departments(user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Policy not found")
    if dept not in managed_departments(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"You can't change {dept} policies.")


class PolicyCreate(BaseModel):
    dept: Literal["IT", "HR"]
    title: Title
    category: Category
    body: PolicyText
    source_name: SourceName | None = None  # the uploaded file's name, if the text came from a file
    notify_everyone: bool = True


class PolicyUpdate(BaseModel):
    # "append": the text is added at the end under a dated heading. "replace": it becomes the
    # whole policy, and the title and category may change too.
    mode: Literal["append", "replace"]
    text: PolicyText
    title: Title | None = None
    category: Category | None = None
    source_name: SourceName | None = None
    notify_everyone: bool = True


# ---------------------------------------------------------------------------------- helpers

def _load_policy(db: Session, article_id: str) -> dict:
    try:
        row = db.execute(
            text("""SELECT id, dept, category, title, body, source_name, version, updated_at, updated_by_name
                    FROM knowledge_articles WHERE id = :id AND archived_at IS NULL"""),
            {"id": article_id},
        ).mappings().first()
    except Exception:  # noqa: BLE001 - a malformed id is just "not found"
        db.rollback()
        row = None
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Policy not found")
    return dict(row)


def _ensure_title_free(db: Session, dept: str, title: str, except_id: str | None = None) -> None:
    clash = db.execute(
        text("""SELECT 1 FROM knowledge_articles
                WHERE dept = :dept AND lower(title) = lower(:title) AND archived_at IS NULL
                  AND (CAST(:except_id AS uuid) IS NULL OR id <> CAST(:except_id AS uuid))"""),
        {"dept": dept, "title": title, "except_id": except_id},
    ).first()
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"There is already a {dept} policy called “{title}”. Open it and update it instead.")


def _index_policy(db: Session, article_id: str, dept: str, category: str, title: str, body: str) -> None:
    """Splits the policy into sections and stores them with their embeddings, replacing the old
    ones: the same chunking and embedding the original policies were indexed with (app/seed)."""
    chunks = chunk_article(title, body)
    embeddings = embed_texts([c.text for c in chunks])
    db.execute(text("DELETE FROM kb_chunks WHERE article_id = :id"), {"id": article_id})
    for chunk, embedding in zip(chunks, embeddings, strict=True):
        db.execute(
            text("""INSERT INTO kb_chunks (article_id, chunk_index, text, embedding, metadata)
                    VALUES (:aid, :idx, :text, CAST(:emb AS vector), CAST(:meta AS jsonb))"""),
            {"aid": article_id, "idx": chunk.chunk_index, "text": chunk.text, "emb": _vector_literal(embedding),
             "meta": json.dumps({"section": chunk.section, "dept": dept, "category": category})},
        )


def _announce(article_id: str, dept: str, title: str, created: bool, actor_id: str, actor_name: str) -> None:
    """Background task: a bell notification for every other active person. Those who can open the
    policy (its own team and admins) get a link to it; everyone else (employees, and the other
    team, for whom the policy still applies as an employee) is pointed to the assistant."""
    with get_engine().connect() as conn:
        people = conn.execute(
            text("SELECT id, role FROM users WHERE is_active AND id <> :me"), {"me": actor_id}
        ).all()
    heading = f"{'New' if created else 'Updated'} {dept} policy: {title}"
    did = "added" if created else "updated"
    for person_id, role in people:
        if role == "admin" or TEAM_OF_ROLE.get(role) == dept:
            notify(str(person_id), "policy", heading,
                   f"{actor_name} {did} the {dept} policy “{title}”. The assistant answers from it from now on.",
                   link=f"/app/kb?article={article_id}")
        else:
            notify(str(person_id), "policy", heading,
                   f"{actor_name} {did} the {dept} policy “{title}”. Ask the Assistant if you have any questions about it.")


def _shape(row: dict) -> dict:
    return {k: (str(v) if k == "id" else v) for k, v in row.items()}


# ---------------------------------------------------------------------------------- endpoints

@router.get("/articles")
def list_policies(current_user: User = Depends(_staff), db: Session = Depends(get_db)):
    rows = db.execute(
        text("""SELECT id, dept, category, title, source_name, version, updated_at, updated_by_name, changed_in_app
                FROM knowledge_articles WHERE archived_at IS NULL AND dept = ANY(:depts)
                ORDER BY updated_at DESC, dept, title"""),
        {"depts": visible_departments(current_user)},
    ).mappings().all()
    return {"policies": [_shape(dict(r)) for r in rows], "manage_departments": managed_departments(current_user)}


@router.get("/articles/{article_id}/versions")
def policy_versions(article_id: str, current_user: User = Depends(_staff), db: Session = Depends(get_db)):
    if _load_policy(db, article_id)["dept"] not in visible_departments(current_user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Policy not found")
    rows = db.execute(
        text("""SELECT version, title, category, body, source_name, written_by_name, written_at
                FROM knowledge_article_versions WHERE article_id = :id ORDER BY version DESC"""),
        {"id": article_id},
    ).mappings().all()
    return {"versions": [dict(r) for r in rows]}


@router.post("/articles", status_code=201)
def create_policy(body: PolicyCreate, background: BackgroundTasks,
                  current_user: User = Depends(_staff), db: Session = Depends(get_db)):
    if body.dept not in managed_departments(current_user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"You can't add {body.dept} policies.")
    _ensure_title_free(db, body.dept, body.title)
    article_id = str(db.execute(
        text("""INSERT INTO knowledge_articles (dept, category, title, body, source_name, changed_in_app, updated_by_name)
                VALUES (:dept, :category, :title, :body, :source, true, :by) RETURNING id"""),
        {"dept": body.dept, "category": body.category, "title": body.title, "body": body.body,
         "source": body.source_name or WRITTEN_IN_APP, "by": current_user.name},
    ).scalar_one())
    _index_policy(db, article_id, body.dept, body.category, body.title, body.body)
    db.commit()
    log_action(str(current_user.id), "policy_added", "knowledge_article", article_id,
               {"dept": body.dept, "title": body.title, "category": body.category, "source": body.source_name})
    if body.notify_everyone:
        background.add_task(_announce, article_id, body.dept, body.title, True, str(current_user.id), current_user.name)
    return _shape(_load_policy(db, article_id))


@router.put("/articles/{article_id}")
def update_policy(article_id: str, body: PolicyUpdate, background: BackgroundTasks,
                  current_user: User = Depends(_staff), db: Session = Depends(get_db)):
    old = _load_policy(db, article_id)
    _require_can_manage(current_user, old["dept"])

    if body.mode == "append":
        heading = f"## Update ({datetime.now(timezone.utc):%d %B %Y})"
        new_title, new_category = old["title"], old["category"]
        new_body = f"{old['body'].rstrip()}\n\n{heading}\n{body.text}"
        new_source = old["source_name"]  # the policy as a whole still comes from where it did
    else:
        new_title, new_category = body.title or old["title"], body.category or old["category"]
        new_body = body.text
        new_source = body.source_name or WRITTEN_IN_APP
    if len(new_body) > 2 * MAX_TEXT_CHARS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "This policy is getting too long. Replace the whole text with a shorter version instead.")
    if new_title.lower() != old["title"].lower():
        _ensure_title_free(db, old["dept"], new_title, except_id=article_id)

    # Keep the version being replaced.
    db.execute(
        text("""INSERT INTO knowledge_article_versions
                    (article_id, version, title, category, body, source_name, written_by_name, written_at)
                VALUES (:id, :version, :title, :category, :body, :source, :by, :at)
                ON CONFLICT (article_id, version) DO NOTHING"""),
        {"id": article_id, "version": old["version"], "title": old["title"], "category": old["category"],
         "body": old["body"], "source": old["source_name"], "by": old["updated_by_name"], "at": old["updated_at"]},
    )
    db.execute(
        text("""UPDATE knowledge_articles
                SET title = :title, category = :category, body = :body, source_name = :source,
                    version = version + 1, updated_at = now(), updated_by_name = :by, changed_in_app = true
                WHERE id = :id"""),
        {"id": article_id, "title": new_title, "category": new_category, "body": new_body,
         "source": new_source, "by": current_user.name},
    )
    _index_policy(db, article_id, old["dept"], new_category, new_title, new_body)
    db.commit()
    log_action(str(current_user.id), "policy_updated", "knowledge_article", article_id,
               {"dept": old["dept"], "title": new_title, "mode": body.mode, "from_version": old["version"],
                "source": body.source_name})
    if body.notify_everyone:
        background.add_task(_announce, article_id, old["dept"], new_title, False, str(current_user.id), current_user.name)
    return _shape(_load_policy(db, article_id))


@router.delete("/articles/{article_id}")
def remove_policy(article_id: str, current_user: User = Depends(_staff), db: Session = Depends(get_db)):
    old = _load_policy(db, article_id)
    _require_can_manage(current_user, old["dept"])
    db.execute(
        text("UPDATE knowledge_articles SET archived_at = now(), changed_in_app = true WHERE id = :id"),
        {"id": article_id},
    )
    db.commit()
    log_action(str(current_user.id), "policy_removed", "knowledge_article", article_id,
               {"dept": old["dept"], "title": old["title"], "version": old["version"]})
    return {"id": article_id, "removed": True}


# ---------------------------------------------------------------------------------- reading files

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_text(data: bytes) -> tuple[str, str | None]:
    """Text of a Word .docx file (headings become '## ' so the policy splits into sections),
    and the document's title if it has one."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                raise ValueError("too large")
            root = ElementTree.fromstring(archive.read(info))
    except (zipfile.BadZipFile, KeyError, ValueError, ElementTree.ParseError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "This doesn't look like a Word (.docx) file, or it is damaged.") from exc

    lines: list[str] = []
    doc_title = None
    for paragraph in root.iter(f"{_W}p"):
        parts = []
        for node in paragraph.iter():
            if node.tag == f"{_W}t":
                parts.append(node.text or "")
            elif node.tag == f"{_W}tab":
                parts.append("\t")
            elif node.tag in (f"{_W}br", f"{_W}cr"):
                parts.append("\n")
        line = "".join(parts).strip()
        style_node = paragraph.find(f"{_W}pPr/{_W}pStyle")
        style = (style_node.get(f"{_W}val") or "").lower() if style_node is not None else ""
        if not line:
            lines.append("")
        elif style == "title" and doc_title is None:
            doc_title = line
        elif style.startswith("heading"):
            lines.extend(["", f"## {line}"])
        elif paragraph.find(f"{_W}pPr/{_W}numPr") is not None:
            lines.append(f"- {line}")
        else:
            lines.append(line)
    return "\n".join(lines), doc_title


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "This PDF is password-protected. Remove the password and try again.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"This PDF has more than {MAX_PDF_PAGES} pages. Please split it into smaller policies.")
        return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - any parser failure means we couldn't read it
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "This PDF couldn't be read. It may be damaged.") from exc


def _plain_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _tidy(raw: str) -> str:
    raw = _CONTROL_CHARS.sub("", raw.replace("\r\n", "\n").replace("\r", "\n"))
    lines = [line.rstrip() for line in raw.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


@router.post("/extract-text")
def extract_text(file: UploadFile = File(...), current_user: User = Depends(_staff)):
    """Reads the text out of an uploaded policy file so the person can check it before saving.
    Nothing is stored here: the policy is only saved when they press Save."""
    if not managed_departments(current_user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can't add policies.")
    data = file.file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "This file is bigger than 10 MB.")
    name = Path(file.filename or "policy").name
    suffix = Path(name).suffix.lower()
    doc_title = None
    if suffix in (".txt", ".md"):
        raw = _plain_text(data)
    elif suffix == ".docx":
        raw, doc_title = _docx_text(data)
    elif suffix == ".pdf":
        raw = _pdf_text(data)
    elif suffix == ".doc":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            "Old Word (.doc) files can't be read. Open it in Word, save it as .docx and upload that.")
    else:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Please upload a PDF, Word (.docx), .txt or .md file.")

    body = _tidy(raw)
    if len(body) < 20:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "No text could be read from this file. If it's a scanned document, type or paste the text instead.")
    if len(body) > MAX_TEXT_CHARS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"This file has more than {MAX_TEXT_CHARS:,} characters of text. Please split it into smaller policies.")
    suggested = doc_title or re.sub(r"[_-]+", " ", Path(name).stem).strip()
    return {"text": body, "file_name": name, "suggested_title": suggested[:200]}
