"""Turn an uploaded file into a case: {question, documents: [{id, text}]}.

Supported: .txt / .md, .csv, .json, .docx (stdlib zip+xml), .pdf (pypdf).
Text is split into records like this:
  1. Lines that start with an ID ("D1: ...", "[D1] ...", "R2 - ...") start a record; following
     lines without an ID are appended to it.
  2. Otherwise blank-line separated paragraphs become records.
  3. A single paragraph is split line by line.
A line "Question: ..." (or a short first line ending in "?") fills the question.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from xml.etree import ElementTree

MAX_BYTES = 10 * 1024 * 1024
TEXT_TYPES = (".txt", ".md", ".text", ".log")

_ID_LINE = re.compile(
    r"^\s*(?:\[(?P<a>[A-Za-z]{1,4}-?\d{1,4})\]|\(?(?P<b>[A-Za-z]{1,4}-?\d{1,4})\)?\s*[:.)\-–—|])\s*(?P<text>.*)$")
_QUESTION = re.compile(r"^\s*(?:question|q)\s*[:\-–]\s*(?P<q>.+)$", re.I)
_BULLET = re.compile(r"^\s*(?:[-*•▪◦]|\d{1,3}[.)])\s+")


class ExtractError(ValueError):
    pass


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            if enc == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return text
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as e:
        raise ExtractError("This .docx file could not be opened") from e
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ElementTree.fromstring(xml)
    paras = []
    for p in root.iter(f"{ns}p"):
        parts = []
        for node in p.iter():
            if node.tag == f"{ns}t" and node.text:
                parts.append(node.text)
            elif node.tag in (f"{ns}tab",):
                parts.append(" ")
            elif node.tag in (f"{ns}br", f"{ns}cr"):
                parts.append("\n")
        paras.append("".join(parts))
    # Word paragraphs are records-ish: keep each on its own line, blank line between non-empty ones
    return "\n".join(paras)


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise ExtractError("PDF support needs the pypdf package: pip install pypdf") from e
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as e:
        raise ExtractError(f"This PDF could not be read ({e.__class__.__name__})") from e
    text = "\n\n".join(pages)
    if not text.strip():
        raise ExtractError("No text found in this PDF (it may be a scanned image)")
    return text


def _from_json(text: str) -> dict:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ExtractError(f"Invalid JSON: {e.msg} (line {e.lineno})") from e
    question = ""
    docs = data
    if isinstance(data, dict):
        question = str(data.get("question") or "")
        docs = data.get("documents") or data.get("records") or data.get("docs") or []
        if isinstance(docs, dict):
            docs = [{"id": k, "text": v} for k, v in docs.items()]
    if not isinstance(docs, list):
        raise ExtractError("JSON must be a list of records or an object with a 'documents' list")
    out = []
    for i, d in enumerate(docs):
        if isinstance(d, str):
            out.append({"id": f"D{i + 1}", "text": d})
        elif isinstance(d, dict):
            out.append({"id": str(d.get("id") or f"D{i + 1}"),
                        "text": str(d.get("text") or d.get("content") or d.get("body") or "")})
    return {"question": question, "documents": out}


def _from_csv(text: str) -> dict:
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if not rows:
        return {"question": "", "documents": []}
    head = [h.strip().lower() for h in rows[0]]
    id_col = next((i for i, h in enumerate(head) if h in ("id", "doc_id", "record_id")), None)
    text_col = next((i for i, h in enumerate(head) if h in ("text", "content", "record", "body", "document")), None)
    if id_col is not None or text_col is not None:
        rows = rows[1:]
    else:
        id_col, text_col = (0, 1) if all(len(r) >= 2 for r in rows) else (None, 0)
    if text_col is None:
        text_col = 1 if id_col == 0 else 0
    docs = []
    for i, r in enumerate(rows):
        t = r[text_col].strip() if text_col < len(r) else ""
        rid = r[id_col].strip() if id_col is not None and id_col < len(r) else ""
        if t:
            docs.append({"id": rid or f"D{i + 1}", "text": t})
    return {"question": "", "documents": docs}


def split_records(text: str) -> dict:
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    question = ""
    kept = []
    for ln in lines:
        m = _QUESTION.match(ln)
        if m and not question:
            question = m.group("q").strip()
            continue
        kept.append(ln)
    if not question:  # a short opening line that asks something
        first = next((i for i, ln in enumerate(kept) if ln.strip()), None)
        if first is not None and kept[first].strip().endswith("?") and len(kept[first]) < 200 \
                and not _ID_LINE.match(kept[first]):
            question = kept[first].strip()
            kept[first] = ""

    docs: list[dict] = []
    if any(_ID_LINE.match(ln) for ln in kept):
        cur = None
        for ln in kept:
            m = _ID_LINE.match(ln)
            if m:
                cur = {"id": (m.group("a") or m.group("b")).upper(), "text": m.group("text").strip()}
                docs.append(cur)
            elif cur is not None and ln.strip():
                cur["text"] = (cur["text"] + " " + ln.strip()).strip()
    else:
        paras, buf = [], []
        for ln in kept:
            if ln.strip():
                buf.append(ln.strip())
            elif buf:
                paras.append(buf)
                buf = []
        if buf:
            paras.append(buf)
        chunks = [ln for p in paras for ln in p] if len(paras) == 1 else [" ".join(p) for p in paras]
        docs = [{"id": f"D{i + 1}", "text": _BULLET.sub("", c).strip()} for i, c in enumerate(chunks)]

    # unique IDs, no empty records
    seen: dict[str, int] = {}
    out = []
    for d in docs:
        if not d["text"]:
            continue
        rid = d["id"]
        if rid in seen:
            seen[rid] += 1
            rid = f"{rid}-{seen[d['id']]}"
        else:
            seen[rid] = 1
        out.append({"id": rid, "text": re.sub(r"\s+", " ", d["text"])})
    return {"question": question, "documents": out}


def extract_case(filename: str, data: bytes) -> dict:
    if len(data) > MAX_BYTES:
        raise ExtractError("File is larger than 10 MB")
    if not data.strip():
        raise ExtractError("The file is empty")
    name = (filename or "").lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        case = split_records(_pdf_text(data))
    elif name.endswith(".docx"):
        case = split_records(_docx_text(data))
    elif name.endswith(".json"):
        case = _from_json(_decode(data))
    elif name.endswith(".csv"):
        case = _from_csv(_decode(data))
    elif name.endswith(TEXT_TYPES) or "." not in name:
        case = split_records(_decode(data))
    elif name.endswith(".doc"):
        raise ExtractError("Old .doc files are not supported: save it as .docx or PDF")
    else:
        raise ExtractError("Unsupported file type: use PDF, DOCX, TXT, CSV or JSON")
    if not case["documents"]:
        raise ExtractError("No records found in this file")
    return case
