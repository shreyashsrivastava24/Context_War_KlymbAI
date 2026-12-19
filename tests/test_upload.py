import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import extract
from app.main import app

client = TestClient(app)


def up(name, data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return client.post(f"/api/upload?filename={name}", content=data)


def test_txt_with_ids_and_question():
    text = """Question: Does Asha qualify for the Nexa drive?

D1: Nexa drive - final policy: a CGPA of at least 7.0 and zero active backlogs are required.
D2: Draft policy (proposed): CGPA at least 7.5.
[D3] Exam Cell: Asha has a 7.2 CGPA,
which was verified in May.
D5 - Registrar: Asha has no active backlogs.
"""
    r = up("case.txt", text).json()
    assert r["question"] == "Does Asha qualify for the Nexa drive?"
    assert [d["id"] for d in r["documents"]] == ["D1", "D2", "D3", "D5"]
    assert r["documents"][2]["text"] == "Exam Cell: Asha has a 7.2 CGPA, which was verified in May."


def test_txt_paragraphs_without_ids():
    text = "Does Asha qualify for Nexa?\n\nNexa final policy: CGPA at least 7.0.\n\nExam Cell: Asha has\na CGPA of 7.2.\n"
    r = up("notes.txt", text).json()
    assert r["question"] == "Does Asha qualify for Nexa?"
    assert r["documents"] == [{"id": "D1", "text": "Nexa final policy: CGPA at least 7.0."},
                              {"id": "D2", "text": "Exam Cell: Asha has a CGPA of 7.2."}]


def test_txt_one_block_split_by_lines_and_bullets():
    r = up("list.md", "- Nexa final policy: CGPA at least 7.0.\n- Asha has a 7.2 CGPA.\n3. Asha has no backlogs.").json()
    assert [d["text"] for d in r["documents"]] == ["Nexa final policy: CGPA at least 7.0.", "Asha has a 7.2 CGPA.",
                                                  "Asha has no backlogs."]
    assert r["question"] == ""


def test_duplicate_ids_are_made_unique():
    r = up("dup.txt", "D1: first\nD1: second").json()
    assert [d["id"] for d in r["documents"]] == ["D1", "D1-2"]


def test_csv_with_header_and_without():
    r = up("r.csv", 'id,text\nP1,"Final policy: CGPA at least 7.0"\nR1,Asha has 7.2\n').json()
    assert r["documents"] == [{"id": "P1", "text": "Final policy: CGPA at least 7.0"}, {"id": "R1", "text": "Asha has 7.2"}]
    r = up("r.csv", "X1,hello\nX2,world\n").json()
    assert [d["id"] for d in r["documents"]] == ["X1", "X2"]


def test_json_case_and_list():
    case = {"question": "Q?", "documents": [{"id": "A", "text": "one"}, "two"]}
    r = up("c.json", json.dumps(case)).json()
    assert r["question"] == "Q?" and r["documents"] == [{"id": "A", "text": "one"}, {"id": "D2", "text": "two"}]
    assert up("c.json", '{"bad json"').status_code == 422


def _docx(paragraphs):
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_docx():
    data = _docx(["Question: Does Asha qualify for Nexa?", "Nexa final policy: CGPA at least 7.0.", "Asha has a 7.2 CGPA."])
    r = up("case.docx", data).json()
    assert r["question"] == "Does Asha qualify for Nexa?"
    assert [d["text"] for d in r["documents"]] == ["Nexa final policy: CGPA at least 7.0.", "Asha has a 7.2 CGPA."]


def _pdf(lines):
    """A minimal one-page PDF with one text line per entry."""
    ops = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(f"({ln}) Tj T*" for ln in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(ops)} >>\nstream\n{ops}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def test_pdf():
    r = up("case.pdf", _pdf(["D1: Nexa final policy: CGPA at least 7.0.", "D3: Asha has a 7.2 CGPA."]))
    assert r.status_code == 200, r.text
    assert [d["id"] for d in r.json()["documents"]] == ["D1", "D3"]


@pytest.mark.parametrize("name,data,msg", [
    ("empty.txt", b"   ", "empty"),
    ("old.doc", b"\xd0\xcf\x11\xe0 binary", ".docx"),
    ("pic.png", b"\x89PNG data", "Unsupported"),
    ("blank.pdf", None, "No text"),
])
def test_errors(name, data, msg):
    r = up(name, _pdf([]) if data is None else data)
    assert r.status_code == 422 and msg in r.json()["error"]


def test_uploaded_case_runs_end_to_end():
    text = ("Question: Does Asha qualify for the Nexa drive?\n"
            "D1: Nexa drive - final policy: a CGPA of at least 7.0 and zero active backlogs are required.\n"
            "D3: Exam Cell: Asha has a 7.2 CGPA.\nD5: Registrar: Asha has no active backlogs.\n")
    case = up("case.txt", text).json()
    r = client.post("/api/context-war?mode=rules", json={"question": case["question"], "documents": case["documents"]}).json()
    assert r["decision"] == "eligible" and sorted(r["evidence"]) == ["D1", "D3", "D5"]
