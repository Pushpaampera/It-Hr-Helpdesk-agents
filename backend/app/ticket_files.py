"""Checks for files people attach to tickets (routers/tickets.py).

Only a short list of everyday file types is accepted: images (PNG, JPG, GIF, WebP), PDF, Word
(.docx), Excel (.xlsx) and plain text (.txt, .log, .csv). Each file's contents are checked against
its extension, so a renamed program or web page is refused. The type the file is served with later
comes from this check, never from what the browser said.

Deliberately not accepted: archives (.zip, .7z ...), programs and scripts, web pages (.html) and
SVG images (both can carry scripts), and Office files with macros.
"""
import io
import re
import unicodedata
import zipfile
from pathlib import PurePosixPath

from fastapi import HTTPException

MAX_FILE_BYTES = 10 * 1024 * 1024   # 10 MB per file
MAX_FILES_PER_MESSAGE = 5
MAX_NAME_CHARS = 120

# extension -> the content type the file is stored and served with
ALLOWED_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".txt": "text/plain",
    ".log": "text/plain",
    ".csv": "text/csv",
}
ALLOWED_LIST = "images (PNG, JPG, GIF, WebP), PDF, Word (.docx), Excel (.xlsx), or text (.txt, .log, .csv)"

# The part of an Office file that must be there (word/document.xml for Word, xl/workbook.xml for
# Excel). A macro project inside means it's really a macro file renamed.
_OFFICE_MAIN_PART = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml"}
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def clean_filename(raw: str | None) -> str:
    """The file's own name only: no folders, no control characters, at most MAX_NAME_CHARS
    characters (the extension is kept)."""
    name = PurePosixPath((raw or "").replace("\\", "/")).name
    name = unicodedata.normalize("NFC", _CONTROL_CHARS.sub("", name)).strip().strip(".").strip()
    if len(name) > MAX_NAME_CHARS:
        stem, dot, ext = name.rpartition(".")
        ext = f"{dot}{ext}" if dot and len(ext) <= 10 else ""
        name = (stem if ext else name)[: MAX_NAME_CHARS - len(ext)].rstrip() + ext
    return name


def _refuse(name: str, why: str) -> HTTPException:
    return HTTPException(400, f"“{name}” can't be attached: {why}")


def _is_office_file(data: bytes, ext: str) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, ValueError):
        return False
    if "[Content_Types].xml" not in names or _OFFICE_MAIN_PART[ext] not in names:
        return False
    return not any(n.lower().endswith("vbaproject.bin") for n in names)


def _is_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    for encoding in ("utf-8-sig", "cp1252"):  # cp1252: CSVs saved by Excel on Windows
        try:
            data.decode(encoding)
            return True
        except UnicodeDecodeError:
            continue
    return False


def _contents_match(data: bytes, ext: str) -> bool:
    if ext == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext == ".gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if ext == ".webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if ext == ".pdf":
        return b"%PDF-" in data[:1024]
    if ext in _OFFICE_MAIN_PART:
        return _is_office_file(data, ext)
    return _is_text(data)  # .txt, .log, .csv


def check_file(raw_name: str | None, data: bytes) -> tuple[str, str]:
    """Returns (clean file name, content type), or raises a 400 saying what's wrong.
    `data` may be up to one byte longer than the limit (that's how an over-size file is spotted
    without reading all of it)."""
    name = clean_filename(raw_name)
    if not name:
        raise HTTPException(400, "A file without a name can't be attached.")
    ext = PurePosixPath(name).suffix.lower()
    if ext not in ALLOWED_TYPES:
        raise _refuse(name, f"only {ALLOWED_LIST} files can be attached.")
    if not data:
        raise _refuse(name, "the file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise _refuse(name, f"it's bigger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if not _contents_match(data, ext):
        raise _refuse(name, f"it doesn't look like a real {ext} file, or it is damaged.")
    return name, ALLOWED_TYPES[ext]
