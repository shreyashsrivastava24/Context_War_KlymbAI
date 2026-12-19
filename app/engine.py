"""Context War decision engine.

Pipeline:
  1. normalize   - accept many input shapes, keep metadata
  2. annotate    - classify each record (rules + ML), extract facts / criteria
  3. resolve     - drop superseded records (final > draft, correction > record)
  4. decide      - disqualifier first, then missing / conflict, else eligible
  5. evidence    - smallest set of IDs that proves the decision (max 5)

The annotate step can be replaced by the Gemini-based annotator (llm.py);
steps 3-5 are always deterministic so the decision is reproducible.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from . import ml

FIELDS = ["cgpa", "backlogs", "attendance", "class10", "class12", "branch", "grad_year"]
FIELD_LABEL = {
    "cgpa": "CGPA",
    "backlogs": "Active backlogs",
    "attendance": "Attendance %",
    "class10": "Class 10 %",
    "class12": "Class 12 %",
    "branch": "Branch",
    "grad_year": "Graduation year",
}
KINDS = ["policy", "record", "correction", "message", "other"]

# ----------------------------------------------------------------- cue regexes
UNOFFICIAL = re.compile(
    r"\b(whatsapp|telegram|rumou?rs?|heard|forwarded|unverified|unofficial|self[- ]reported|"
    r"claims?|claimed|friend|gossip|group chat|chat message|instagram|reddit|i think|apparently|"
    r"someone said|senior said|bro|lol|guys|dm)\b"
)
OFFICIAL = re.compile(
    r"\b(registrar|exam(?:ination)? cell|placement (?:office|cell)|training (?:and|&) placement|tpo|"
    r"academic (?:office|section)|transcript|controller of examinations|dean|official|verified)\b"
)
CORRECTION = re.compile(
    r"\b(correction|corrected|erratum|errata|amend(?:ed|ment)?|rectif\w+|revised record|supersed\w+|"
    r"replaces?|replacing|updated record|in place of|stands corrected|should read)\b"
)
POLICY = re.compile(
    r"\b(eligibility|eligible candidates|criteria|requires?|required|requirement|minimum|must (?:have|be)|"
    r"open to|policy|cut-?off|shortlist(?:ing)?|at least|no more than)\b"
)
DRAFT = re.compile(r"\b(draft|proposed|tentative|provisional|for discussion|preliminary|under review)\b")
FINAL = re.compile(r"\b(final|approved|confirmed|ratified|notified|official)\b")

STOP = set(
    """does do did is are was can could will would should may might qualify qualifies qualified eligible
    eligibility for the a an of to in on at drive drives placement placements student students campus company
    recruitment hiring job role interview please check whether if and or with under per as according policy
    who which what when how her his their its this that yes no cgpa gpa backlog backlogs final draft record""".split()
)

BRANCH_LONG = {
    "computer science": "CSE", "information technology": "IT", "electronics and communication": "ECE",
    "electrical": "EEE", "mechanical": "ME", "civil": "CIVIL", "artificial intelligence": "AIML",
}
BRANCH_SHORT = {"CSE": "CSE", "CS": "CSE", "IT": "IT", "ECE": "ECE", "EEE": "EEE", "EE": "EEE",
                "ME": "ME", "MECH": "ME", "CIVIL": "CIVIL", "CE": "CIVIL", "AIML": "AIML", "AI&ML": "AIML"}
WORDNUM = {"zero": 0, "no": 0, "nil": 0, "none": 0, "one": 1, "an": 1, "a": 1, "single": 1,
           "a single": 1, "two": 2, "three": 3, "four": 4, "five": 5}


@dataclass
class Doc:
    id: str
    text: str
    index: int
    meta: dict = field(default_factory=dict)
    kind: str = "other"
    official: bool = True
    status: str = "final"            # policies only: draft | final
    supersedes: list = field(default_factory=list)
    facts: dict = field(default_factory=dict)       # field -> value
    criteria: dict = field(default_factory=dict)    # field -> (op, value)
    kind_source: str = "rules"
    kind_conf: float = 1.0
    ml_probs: dict = field(default_factory=dict)
    # filled during resolve / decide
    about_student: bool = False
    about_drive: bool = False
    role: str = "irrelevant"
    note: str = ""


# ------------------------------------------------------------------- normalize
def normalize_documents(raw: Any) -> list[Doc]:
    items: list = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            items.append(v if isinstance(v, dict) and ("text" in v or "content" in v) else {"id": k, "text": v})
            if isinstance(v, dict):
                items[-1].setdefault("id", k)
    elif isinstance(raw, list):
        items = raw
    docs: list[Doc] = []
    for i, d in enumerate(items):
        if isinstance(d, str):
            d = {"id": f"D{i + 1}", "text": d}
        if not isinstance(d, dict):
            continue
        did = d.get("id") or d.get("doc_id") or d.get("document_id") or d.get("ID") or f"D{i + 1}"
        body = d.get("text") or d.get("content") or d.get("body") or d.get("record") or d.get("summary") or ""
        if not isinstance(body, str):
            body = str(body)
        meta = {}
        for k in ("type", "kind", "category", "doc_type", "status", "source", "from", "author", "title", "date", "subject"):
            if d.get(k) not in (None, ""):
                meta[k] = str(d[k])
        head = " | ".join(f"{k}: {v}" for k, v in meta.items())
        docs.append(Doc(id=str(did), text=(head + "\n" + body).strip() if head else body.strip(), index=i, meta=meta))
    return docs


# ------------------------------------------------------------------ extraction
def _num(s: str) -> float | None:
    s = s.strip().lower()
    if s in WORDNUM:
        return float(WORDNUM[s])
    try:
        return float(s)
    except ValueError:
        return None


def _clean_scale(t: str) -> str:
    return re.sub(r"\(?\s*(out of 10|/\s*10(?:\.0)?|on a 10[- ]point scale)\s*\)?", " ", t, flags=re.I)


def extract_cgpa(t: str) -> float | None:
    t = _clean_scale(t)
    m = re.search(r"(?:cgpa|gpa|cpi)[^.;\n]{0,40}?\bfrom\s*(\d{1,2}(?:\.\d{1,2})?)\s*to\s*(\d{1,2}(?:\.\d{1,2})?)", t, re.I)
    if m:
        return float(m.group(2))
    m = re.search(r"(?:cgpa|gpa|cpi)\b[^\d\n]{0,40}?(\d{1,2}(?:\.\d{1,2})?)", t, re.I)
    if m and 0 <= float(m.group(1)) <= 10:
        return float(m.group(1))
    m = re.search(r"(\d{1,2}\.\d{1,2})\s*(?:cgpa|gpa|cpi)\b", t, re.I)
    if m and 0 <= float(m.group(1)) <= 10:
        return float(m.group(1))
    return None


_BL = r"(?:backlogs?|arrears?|kts?|back papers?)"
_BLMOD = r"(?:active\s+|pending\s+|current\s+|live\s+|uncleared\s+|outstanding\s+)?"


def extract_backlogs(t: str) -> int | None:
    low = t.lower()
    m = re.search(_BL + r"[^.;\n]{0,40}?\bfrom\s*(\w+)\s*to\s*(\w+)", low)
    if m and _num(m.group(2)) is not None:
        return int(_num(m.group(2)))
    if re.search(_BL + r"[^.;\n]{0,30}\b(?:all|since|now|been|fully)\s+cleared", low) or \
       re.search(r"\b(?:cleared all|no pending|backlog[- ]free|all backlogs cleared)\b", low):
        if not re.search(r"\b(\d+|one|two|three)\s+" + _BLMOD + r"(?:active|pending)\s+" + _BL, low):
            return 0
    if re.search(r"\b(no|zero|nil|0)\s+" + _BLMOD + _BL, low) or re.search(_BL + r"\s*[:=\-]\s*(none|nil|0)\b", low):
        return 0
    m = re.search(r"\b(\d+|one|two|three|four|five|a single|single|an)\s+" + _BLMOD + _BL, low)
    if m and _num(m.group(1)) is not None:
        return int(_num(m.group(1)))
    m = re.search(_BLMOD + _BL + r"\s*(?:count)?\s*(?:[:=\-]|is|are|of|stands at)\s*(\d+)", low)
    if m:
        return int(m.group(1))
    return None


def _pct(t: str, key: str) -> float | None:
    m = re.search(key + r"\D{0,25}?(\d{1,3}(?:\.\d+)?)\s*%", t, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d{1,3}(?:\.\d+)?)\s*%\s*(?:in\s+)?" + key, t, re.I)
    if m:
        return float(m.group(1))
    return None


K10 = r"(?:10th|class\s*(?:10|x)\b|ssc|(?<!higher )secondary)"
K12 = r"(?:12th|class\s*(?:12|xii)\b|hsc|higher secondary|intermediate)"


def extract_branches(t: str) -> list[str]:
    found: list[str] = []
    for name, code in BRANCH_LONG.items():
        if re.search(r"\b" + name, t, re.I):
            found.append(code)
    for name, code in BRANCH_SHORT.items():
        if re.search(r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])", t):
            found.append(code)
    out: list[str] = []
    for c in found:
        if c not in out:
            out.append(c)
    return out


def extract_years(t: str) -> list[int]:
    ys = re.findall(r"\b(?:batch(?: of)?|class of|graduating(?: in)?|passing out(?: in)?|graduation year:?|pass(?:ing)?-?out year:?)\s*(20\d\d)\b", t, re.I)
    ys += re.findall(r"\b(20\d\d)\s*(?:batch|graduates?|pass-?outs?)\b", t, re.I)
    return sorted({int(y) for y in ys})


def extract_facts(t: str) -> dict:
    f: dict = {}
    v = extract_cgpa(t)
    if v is not None:
        f["cgpa"] = v
    v = extract_backlogs(t)
    if v is not None:
        f["backlogs"] = v
    v = _pct(t, r"attendance")
    if v is not None:
        f["attendance"] = v
    v = _pct(t, K10)
    if v is not None:
        f["class10"] = v
    v = _pct(t, K12)
    if v is not None:
        f["class12"] = v
    if re.search(r"\b(branch|department|dept|stream|programme|program|b\.?tech|major)\b", t, re.I):
        b = extract_branches(t)
        if b:
            f["branch"] = b[0]
    ys = extract_years(t)
    if ys:
        f["grad_year"] = ys[0]
    return f


def _cmp_op(window: str) -> str:
    w = window.lower()
    if re.search(r"\b(or above|and above|or more|or higher|at least|minimum|min\.?|not less than|>=|≥)", w):
        return ">="
    if re.search(r"\b(more than|greater than|above|exceeding|over)\b|>", w):
        return ">"
    return ">="


def extract_criteria(t: str) -> dict:
    c: dict = {}
    tc = _clean_scale(t)
    m = re.search(r"(?:cgpa|gpa|cpi)\b([^\d\n]{0,40}?)(\d{1,2}(?:\.\d{1,2})?)([^.;\n]{0,15})", tc, re.I)
    if m and 0 <= float(m.group(2)) <= 10:
        c["cgpa"] = (_cmp_op(m.group(1) + m.group(3)), float(m.group(2)))
    else:
        m = re.search(r"([^.;\n]{0,30}?)(\d{1,2}\.\d{1,2})([^.;\n]{0,15}?)(?:cgpa|gpa|cpi)\b", tc, re.I)
        if m:
            c["cgpa"] = (_cmp_op(m.group(1) + m.group(3)), float(m.group(2)))
    low = t.lower()
    if re.search(r"\b(no|zero|nil|0)\s+" + _BLMOD + _BL, low) or re.search(_BL + r"[^.;\n]{0,20}\bnot (?:allowed|permitted)", low):
        c["backlogs"] = ("<=", 0)
    else:
        m = re.search(r"\b(?:at most|maximum(?: of)?|max\.?|no more than|not more than|up to|upto|≤|<=)\s*(\d+|one|two|three)\s+" + _BLMOD + _BL, low)
        if m:
            c["backlogs"] = ("<=", int(_num(m.group(1))))
        else:
            m = re.search(r"\b(?:less than|fewer than|below)\s*(\d+|one|two|three)\s+" + _BLMOD + _BL, low)
            if m:
                c["backlogs"] = ("<", int(_num(m.group(1))))
    for fld, key in (("attendance", r"attendance"), ("class10", K10), ("class12", K12)):
        v = _pct(t, key)
        if v is not None:
            c[fld] = (">=", v)
    if re.search(r"\b(branch(?:es)?|department|stream|open to|only for|restricted to|disciplines?)\b", t, re.I):
        b = extract_branches(t)
        if b:
            c["branch"] = ("in", b)
    ys = extract_years(t)
    if ys:
        c["grad_year"] = ("in", ys)
    return c


def check(op: str, req: Any, val: Any) -> bool:
    if op == ">=":
        return float(val) >= float(req)
    if op == ">":
        return float(val) > float(req)
    if op == "<=":
        return float(val) <= float(req)
    if op == "<":
        return float(val) < float(req)
    if op == "==":
        return str(val).upper() == str(req).upper()
    if op == "in":
        reqs = [str(r).upper() for r in (req if isinstance(req, (list, tuple, set)) else [req])]
        return str(val).upper() in reqs
    return False


def fmt_req(op: str, req: Any) -> str:
    if op == "in":
        return "one of " + ", ".join(str(r) for r in req)
    return f"{op} {req:g}" if isinstance(req, (int, float)) else f"{op} {req}"


# --------------------------------------------------------------------- annotate
def annotate_rules(docs: list[Doc]) -> None:
    ids = {d.id for d in docs}
    for d in docs:
        t = d.text
        low = t.lower()
        meta_type = " ".join(d.meta.get(k, "") for k in ("type", "kind", "category", "doc_type")).lower()
        meta_src = " ".join(d.meta.get(k, "") for k in ("source", "from", "author")).lower()
        facts = extract_facts(t)
        crit = extract_criteria(t)

        n_unoff = len(UNOFFICIAL.findall(low)) + len(UNOFFICIAL.findall(meta_src)) * 2
        n_off = len(OFFICIAL.findall(low))
        n_corr = len(CORRECTION.findall(low))
        n_pol = len(POLICY.findall(low))

        scores = {k: 0.0 for k in KINDS}
        scores["message"] += 3 * n_unoff - (1.5 * n_off if n_unoff < 2 else 0)
        scores["correction"] += 2.5 * n_corr + (1 if n_off else 0)
        scores["policy"] += 1.2 * n_pol + 1.5 * len(crit)
        scores["record"] += 1.0 * len(facts) + 0.8 * n_off
        scores["other"] += 0.8

        probs = ml.predict(t)
        for k, p in probs.items():
            scores[k] += 2.0 * p

        kind, source = max(scores, key=scores.get), "rules+ml"
        # explicit metadata beats inference
        for key, k in (("polic", "policy"), ("criteria", "policy"), ("correct", "correction"), ("errat", "correction"),
                       ("message", "message"), ("email", "message"), ("chat", "message"), ("whatsapp", "message"),
                       ("record", "record"), ("transcript", "record"), ("marksheet", "record"), ("notice", "other")):
            if key in meta_type:
                kind, source = k, "metadata"
                break

        # the ML model may only *suggest* "message": without a real hearsay cue a stated fact stays a record
        if kind == "message" and n_unoff == 0 and source != "metadata":
            kind = "policy" if (crit and n_pol) else ("record" if facts else "other")
            source = "rules (ml overruled)"
        # a correction that only restates eligibility rules is a policy update
        if kind == "correction" and crit and not facts:
            kind = "policy"
        ordered = sorted(scores.values(), reverse=True)
        d.kind, d.kind_source, d.ml_probs = kind, source, probs
        d.kind_conf = 1.0 if source == "metadata" else round(min(1.0, (ordered[0] - ordered[1]) / 3 + 0.4), 2)
        d.official = not (n_unoff > 0 and (kind == "message" or n_off == 0)) and kind != "message"
        if "unofficial" in meta_src or "student" in meta_src:
            d.official = False

        if kind == "policy":
            stripped = re.sub(r"\bnot (?:yet )?final\b", " ", low)
            replaces_draft = re.search(r"(replac|supersed|overrid)\w*[^.]{0,40}draft", low)
            if "draft" in (d.meta.get("status", "").lower()):
                d.status = "draft"
            elif "final" in (d.meta.get("status", "").lower()):
                d.status = "final"
            elif replaces_draft or FINAL.search(stripped):
                d.status = "final"
            elif DRAFT.search(low) or re.search(r"\bnot (?:yet )?final\b", low):
                d.status = "draft"
            else:
                d.status = "final"
            d.criteria = crit
        else:
            d.facts = facts

        refs = [r for r in re.findall(r"\b([A-Za-z]{0,4}[-_]?\d{1,4}[A-Za-z]?)\b", t) if r in ids and r != d.id]
        if refs and kind in ("correction", "policy") and (n_corr or re.search(r"draft|earlier|previous", low)):
            d.supersedes = list(dict.fromkeys(refs))


# ------------------------------------------------------------- question parsing
def _tokens(q: str) -> list[str]:
    toks = re.findall(r"\b[A-Z][A-Za-z0-9&\-]*(?:'s)?|\b[A-Z]{1,4}\d{2,}\b", q)
    out = []
    for tk in toks:
        tk = re.sub(r"'s$", "", tk)
        if tk.lower() not in STOP and tk not in out and len(tk) > 1:
            out.append(tk)
    return out


def _has(text: str, tok: str) -> bool:
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(tok) + r"(?![A-Za-z0-9])", text, re.I) is not None


def mentions_student(text: str, toks: list[str]) -> bool:
    if not toks:
        return False
    if all(_has(text, t) for t in toks):
        return True
    first = toks[0]
    for m in re.finditer(r"(?<![A-Za-z])" + re.escape(first) + r"(?:'s)?(?:\s+([A-Z][a-z]+))?", text):
        nxt = m.group(1)
        if not nxt or nxt in toks or nxt.lower() in STOP or len(toks) == 1:
            return True
    return False


def parse_question(q: str, docs: list[Doc]) -> tuple[list[str], list[str]]:
    toks = _tokens(q)
    pol = [d for d in docs if d.kind == "policy"]
    stu = [d for d in docs if d.kind in ("record", "correction")]
    drive, student = [], []
    for tk in toks:
        in_pol = sum(_has(d.text, tk) for d in pol)
        in_stu = sum(_has(d.text, tk) for d in stu)
        if in_pol and in_pol >= in_stu:
            drive.append(tk)
        elif in_stu:
            student.append(tk)
    if not student:  # fall back: remaining tokens that look like names
        student = [t for t in toks if t not in drive][:2]
    return drive, student


# ------------------------------------------------------------- resolve + decide
CUSTOM = "custom"  # pseudo policy id for criteria set by the user, never cited as evidence


def decide(question: str, docs: list[Doc], overrides: dict | None = None) -> dict:
    """overrides: {field: (op, value)} set by the user; replaces that field's policy criterion."""
    overrides = overrides or {}
    drive, student = parse_question(question, docs)
    by_id = {d.id: d for d in docs}

    for d in docs:
        d.about_student = mentions_student(d.text, student)
        d.about_drive = (not drive) or any(_has(d.text, t) for t in drive)

    # ---- supersession
    superseded: dict[str, str] = {}
    for d in docs:
        if d.kind in ("correction", "policy") and d.official:
            for r in d.supersedes:
                if r in by_id:
                    superseded.setdefault(r, d.id)
    policies = [d for d in docs if d.kind == "policy" and d.official and d.about_drive and d.id not in superseded]
    finals = [p for p in policies if p.status == "final"]
    for p in policies:
        if p.status == "draft" and finals:
            superseded.setdefault(p.id, finals[0].id)
    # implicit correction: later official correction overrides earlier records with same fields
    corrections = [d for d in docs if d.kind == "correction" and d.official and d.about_student and d.id not in superseded]
    for c in corrections:
        if c.supersedes:
            continue
        for d in docs:
            if d is c or d.kind not in ("record", "correction") or not d.about_student or d.id in superseded:
                continue
            if d.index < c.index and set(d.facts) & set(c.facts):
                if set(d.facts) <= set(c.facts):
                    superseded[d.id] = c.id

    finals = [p for p in finals if p.id not in superseded]
    drafts = [p for p in policies if p.status == "draft" and p.id not in superseded]

    # ---- roles for UI trace
    for d in docs:
        if d.id in superseded:
            d.role, d.note = "superseded", f"replaced by {superseded[d.id]}"
        elif d.kind == "message" or not d.official:
            d.role = "unofficial" if (d.about_student or d.about_drive) else "irrelevant"
            d.note = "unofficial message - not evidence"
        elif d.kind == "policy":
            d.role = "policy" if d.about_drive else "irrelevant"
            d.note = ("active policy" if d.status == "final" else "draft policy") if d.about_drive else "different drive"
        elif d.kind in ("record", "correction"):
            d.role = "record" if d.about_student else "irrelevant"
            d.note = "official record" if d.about_student else "different student"
        else:
            d.role, d.note = "irrelevant", "not about this question"

    result = {"drive": drive, "student": student, "criteria": [], "decision": "insufficient_info",
              "evidence": [], "reason": ""}

    active = finals or []
    if not active and not overrides:
        ev = [drafts[0].id] if drafts else []
        result["reason"] = "No final policy for this drive" + (" (only a draft exists)" if drafts else "")
        if not ev:
            stu = [d.id for d in docs if d.about_student and d.role == "record"]
            ev = stu[:1] or [docs[0].id] if docs else []
        result["evidence"] = ev
        return _finish(result, docs)

    # ---- merge criteria
    crit: dict[str, list[tuple[str, Any, str]]] = {}
    for p in active:
        for f, (op, v) in p.criteria.items():
            crit.setdefault(f, []).append((op, v, p.id))
    for f, (op, v) in overrides.items():
        crit[f] = [(op, v, CUSTOM)]
    if not crit:
        result["reason"] = "Policy found but no measurable criteria"
        result["evidence"] = [active[0].id] if active else []
        return _finish(result, docs)

    # ---- facts per criterion
    records = [d for d in docs if d.role == "record"]
    rows = []
    for f in FIELDS:
        if f not in crit:
            continue
        reqs = crit[f]
        distinct_reqs = {(op, tuple(v) if isinstance(v, list) else v) for op, v, _ in reqs}
        row = {"field": f, "label": FIELD_LABEL[f], "op": reqs[0][0], "required": reqs[0][1],
               "policy_id": reqs[0][2], "value": None, "source": [], "status": "missing",
               "custom": reqs[0][2] == CUSTOM}
        cands = [d for d in records if f in d.facts]
        if any(d.kind == "correction" for d in cands):
            cands = [d for d in cands if d.kind == "correction"]
        if len(distinct_reqs) > 1:
            row["status"] = "policy_conflict"
            row["source"] = [r[2] for r in reqs]
        elif cands:
            outcomes = {check(row["op"], row["required"], d.facts[f]) for d in cands}
            values = {d.facts[f] for d in cands}
            if len(outcomes) > 1:
                row["status"] = "conflict"
                row["value"] = " vs ".join(str(v) for v in sorted(values, key=str))
                row["source"] = [d.id for d in cands]
            else:
                row["value"] = cands[-1].facts[f]
                row["source"] = [cands[-1].id]
                row["status"] = "pass" if outcomes.pop() else "fail"
        rows.append(row)
    result["criteria"] = rows

    fails = [r for r in rows if r["status"] == "fail"]
    unclear = [r for r in rows if r["status"] in ("missing", "conflict", "policy_conflict")]
    if fails:
        r = fails[0]
        result["decision"] = "ineligible"
        result["evidence"] = [r["policy_id"], r["source"][0]]
        who = "your custom cutoff" if r["custom"] else "policy"
        result["reason"] = f"{r['label']} is {r['value']}, {who} needs {fmt_req(r['op'], r['required'])}"
    elif unclear:
        r = unclear[0]
        result["decision"] = "insufficient_info"
        if r["status"] == "missing":
            result["evidence"] = [r["policy_id"]] if not r["custom"] else [p.id for p in active[:1]]
            result["reason"] = f"No official record of {r['label']}"
        elif r["status"] == "conflict":
            result["evidence"] = [r["policy_id"]] + r["source"]
            result["reason"] = f"Official records disagree on {r['label']} ({r['value']})"
        else:
            result["evidence"] = r["source"]
            result["reason"] = f"Final policies disagree on {r['label']}"
    else:
        # greedy minimal cover: policies covering criteria + records covering facts
        need_p = {r["field"] for r in rows if not r["custom"]}
        need_r = {r["field"] for r in rows}
        ev: list[str] = []
        pol_cover = {p.id: {f for f in p.criteria if f in need_p} for p in active}
        while need_p and pol_cover:
            pid = max(pol_cover, key=lambda k: len(pol_cover[k] & need_p))
            ev.append(pid)
            need_p -= pol_cover.pop(pid)
        rec_cover: dict[str, set] = {}
        for r in rows:
            rec_cover.setdefault(r["source"][0], set()).add(r["field"])
        for d in records:  # a single record may prove several fields
            ok = {r["field"] for r in rows if r["field"] in d.facts and d.facts[r["field"]] == r["value"]}
            if ok:
                rec_cover[d.id] = ok
        while need_r and rec_cover:
            rid = max(rec_cover, key=lambda k: (len(rec_cover[k] & need_r), -by_id[k].index))
            ev.append(rid)
            need_r -= rec_cover.pop(rid)
        result["decision"] = "eligible"
        result["evidence"] = ev
        result["reason"] = "Every criterion " + ("(including your custom cutoff) " if overrides else "of the final policy ") + "is met by official records"
    return _finish(result, docs)


def _finish(result: dict, docs: list[Doc]) -> dict:
    valid = {d.id for d in docs}
    ev = [e for e in dict.fromkeys(result["evidence"]) if e in valid][:5]
    if not ev and docs:
        ev = [docs[0].id]
    result["evidence"] = ev
    for d in docs:
        if d.id in ev:
            d.role = "cited"
    result["documents"] = [
        {"id": d.id, "kind": d.kind, "official": d.official, "status": d.status if d.kind == "policy" else None,
         "role": d.role, "note": d.note, "facts": d.facts, "criteria": {k: list(v) for k, v in d.criteria.items()},
         "supersedes": d.supersedes, "confidence": d.kind_conf, "classified_by": d.kind_source,
         "ml": d.ml_probs, "about_student": d.about_student}
        for d in docs
    ]
    return result


def run(question: str, documents: Any, annotator=None, overrides: dict | None = None) -> dict:
    docs = normalize_documents(documents)
    if not docs:
        return {"decision": "insufficient_info", "evidence": [], "reason": "No documents", "documents": [], "criteria": []}
    (annotator or annotate_rules)(docs)
    return decide(question or "", docs, overrides)
