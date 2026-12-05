"""Document pipeline: extract -> clean -> split into overlapping chunks (with page / section metadata)."""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

SUPPORTED = {".pdf", ".docx", ".txt", ".md"}

HEADING_RE = re.compile(
    r"^(#{1,4}\s+.+|\d+(\.\d+)*[.)]?\s+[A-Z][^.!?:;]{2,70}|[A-Z][A-Z0-9 &/,\-]{3,70})$"
)
HEADING_STRIP_RE = re.compile(r"^(#{1,4}\s+|\d+(\.\d+)*[.)]?\s+)")
PAGE_NUM_RE = re.compile(r"^(page\s*)?\d{1,4}(\s*(of|/)\s*\d{1,4})?$", re.I)


class ExtractionError(Exception):
    """Raised when a file cannot be read or has no extractable text."""


@dataclass
class Unit:
    page: int | None
    section: str | None
    text: str


@dataclass
class Chunk:
    index: int
    page: int | None
    section: str | None
    text: str


def file_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- extraction
def _read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _extract_pdf_pages(path: Path) -> list[str]:
    try:
        import fitz  # PyMuPDF

        try:
            with fitz.open(str(path)) as doc:
                return [page.get_text("text") for page in doc]
        except Exception as exc:
            raise ExtractionError(f"Unreadable PDF: {exc}") from exc
    except ImportError:
        pass
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ExtractionError("PDF support needs PyMuPDF: pip install pymupdf") from exc
    try:
        return [(p.extract_text() or "") for p in PdfReader(str(path)).pages]
    except Exception as exc:
        raise ExtractionError(f"Unreadable PDF: {exc}") from exc


def _strip_repeated_lines(pages: list[list[str]]) -> list[list[str]]:
    """Drop running headers/footers (a line repeated on most pages) and bare page numbers."""
    norm = lambda s: re.sub(r"\d+", "#", s.strip().lower())  # noqa: E731
    repeated: set[str] = set()
    if len(pages) >= 3:
        counts = Counter(n for p in pages for n in {norm(line) for line in p if line.strip()})
        repeated = {n for n, c in counts.items() if c >= 0.6 * len(pages) and len(n) < 120}
    return [
        [l for l in p if l.strip() and not PAGE_NUM_RE.match(l.strip()) and norm(l) not in repeated]
        for p in pages
    ]


def _entries_to_units(entries: list[tuple[int | None, str, bool]]) -> list[Unit]:
    """entries: (page, line, is_heading). Groups lines into units that never cross a page or heading."""
    units: list[Unit] = []
    section: str | None = None
    buf: list[str] = []
    buf_page: int | None = None

    def flush() -> None:
        nonlocal buf
        text = " ".join(buf).strip()
        if len(text.split()) >= 3:
            units.append(Unit(buf_page, section, text))
        buf = []

    for page, line, is_heading in entries:
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue
        if is_heading:
            flush()
            section = HEADING_STRIP_RE.sub("", line).strip()
            buf_page = page
            buf = [section + "."]
            continue
        if buf and page != buf_page:
            flush()
        if not buf:
            buf_page = page
            if section:
                buf.append(section + ".")
        if buf and buf[-1].endswith("-") and line[:1].islower():  # re-join hyphenated line breaks
            buf[-1] = buf[-1][:-1] + line
        else:
            buf.append(line)
    flush()
    return units


def extract_units(path: str | Path) -> tuple[list[Unit], dict]:
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise ExtractionError(f"Unsupported file type '{ext}'. Use PDF, DOCX or TXT.")

    entries: list[tuple[int | None, str, bool]] = []
    meta: dict = {"pages": None}

    if ext == ".pdf":
        pages = [p.splitlines() for p in _extract_pdf_pages(path)]
        meta["pages"] = len(pages)
        pages = _strip_repeated_lines(pages)
        for pno, lines in enumerate(pages, start=1):
            for line in lines:
                entries.append((pno, line, bool(HEADING_RE.match(line.strip()))))
    elif ext == ".docx":
        try:
            from docx import Document
            from docx.table import Table
            from docx.text.paragraph import Paragraph

            doc = Document(str(path))
        except Exception as exc:
            raise ExtractionError(f"Unreadable DOCX: {exc}") from exc
        for child in doc.element.body.iterchildren():
            if child.tag.endswith("}p"):
                para = Paragraph(child, doc)
                text = para.text.strip()
                style = (para.style.name or "") if para.style is not None else ""
                if text:
                    entries.append((None, text, style.startswith(("Heading", "Title"))))
            elif child.tag.endswith("}tbl"):
                for row in Table(child, doc).rows:
                    cells: list[str] = []
                    for cell in row.cells:
                        t = cell.text.strip()
                        if t and (not cells or cells[-1] != t):
                            cells.append(t)
                    if cells:
                        entries.append((None, " | ".join(cells), False))
    else:  # txt / md
        for line in _read_text_file(path).splitlines():
            if line.strip():
                entries.append((None, line, bool(HEADING_RE.match(line.strip()))))

    units = _entries_to_units(entries)
    if not units:
        raise ExtractionError("No extractable text found (scanned or empty document - OCR is out of scope).")
    return units, meta


# --------------------------------------------------------------------------- chunking
def window_words(words: list[str], size: int, overlap: int) -> list[str]:
    """Overlapping word windows. Count = ceil((N - overlap) / (size - overlap)) for N > size."""
    if size <= overlap or overlap < 0:
        raise ValueError("chunk size must be larger than overlap")
    if len(words) <= size:
        return [" ".join(words)]
    step, out, start = size - overlap, [], 0
    while True:
        out.append(" ".join(words[start : start + size]))
        if start + size >= len(words):
            break
        start += step
    return out


def chunk_units(units: list[Unit], size: int = 150, overlap: int = 30) -> list[Chunk]:
    chunks: list[Chunk] = []
    for u in units:
        for text in window_words(u.text.split(), size, overlap):
            chunks.append(Chunk(len(chunks), u.page, u.section, text))
    return chunks
