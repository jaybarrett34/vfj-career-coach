"""Resume file → plain text. In memory only; the raw file is never stored."""

from __future__ import annotations

import io
import re
import unicodedata

from fastapi import HTTPException

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"  # .docx is a zip
MAX_PAGES = 10


def sniff(data: bytes, filename: str | None) -> str:
    """Decide type by magic bytes, never by the client-supplied MIME type."""
    if data.startswith(PDF_MAGIC):
        return "pdf"
    if data.startswith(ZIP_MAGIC) and (filename or "").lower().endswith(".docx"):
        return "docx"
    try:
        data[:4096].decode("utf-8")
        if (filename or "").lower().endswith((".txt", ".md")):
            return "txt"
    except UnicodeDecodeError:
        pass
    raise HTTPException(415, "Upload a PDF, DOCX or TXT file.")


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise HTTPException(422, "This PDF is password-protected. Export an unlocked copy or paste the text.")
    if len(reader.pages) > MAX_PAGES:
        raise HTTPException(422, f"That's over {MAX_PAGES} pages — upload just your resume.")
    return "\n".join((p.extract_text() or "") for p in reader.pages)


def _docx(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    lines = [p.text for p in doc.paragraphs]
    for table in doc.tables:  # many resume templates put content in tables
        for row in table.rows:
            lines.append(" | ".join(c.text for c in row.cells))
    return "\n".join(lines)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("•", "\n• ").replace("", "\n• ").replace("▪", "\n• ")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return "".join(ch for ch in text if ch == "\n" or ch.isprintable()).strip()


def extract_text(data: bytes, filename: str | None) -> str:
    kind = sniff(data, filename)
    try:
        raw = _pdf(data) if kind == "pdf" else _docx(data) if kind == "docx" else data.decode("utf-8", "ignore")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(422, "We couldn't read that file. Try another export, or paste the text.") from e
    text = normalize(raw)
    if len(text.split()) < 40:
        raise HTTPException(
            422, "We couldn't read text from this file (it may be a scanned image). Paste your resume instead."
        )
    return text
