"""FastAPI server: POST /api/context-war plus helper endpoints and the website."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import engine, extract, llm, ml, samples

DEFAULT_MODE = os.environ.get("CONTEXT_WAR_MODE", "hybrid")  # rules | hybrid | ai
STATIC = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Context War", version="1.0")


class CaseIn(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)
    case_id: str | None = Field(default=None, alias="case_id")
    question: str = ""
    documents: Any = Field(default_factory=list)
    # e.g. {"cgpa": {"op": ">=", "value": 7.5}} - replaces that field's policy criterion
    custom_criteria: dict[str, Any] | None = None


NUMERIC_OPS = {">=", ">", "<=", "<"}


def parse_overrides(raw: dict | None) -> dict:
    out = {}
    for field, spec in (raw or {}).items():
        if field not in engine.FIELDS or field in ("branch", "grad_year") or not isinstance(spec, dict):
            continue
        op = spec.get("op", ">=")
        try:
            value = float(spec["value"])
        except (KeyError, TypeError, ValueError):
            continue
        if op in NUMERIC_OPS:
            out[field] = (op, int(value) if field == "backlogs" else value)
    return out


def solve(case: CaseIn, mode: str) -> dict:
    t0 = time.perf_counter()
    q = case.question
    extra = case.model_extra or {}
    docs = case.documents or extra.get("records") or extra.get("docs") or []
    used = "rules"
    ov = parse_overrides(case.custom_criteria)
    if mode == "ai" and llm.available():
        res, used = engine.run(q, docs, llm.annotate_llm(q), ov), "ai"
    else:
        res = engine.run(q, docs, overrides=ov)
        weak = [d for d in res["documents"] if d["confidence"] < 0.5 and (d["about_student"] or d["kind"] == "policy")]
        if mode == "hybrid" and llm.available() and (res["decision"] == "insufficient_info" or weak):
            res, used = engine.run(q, docs, llm.annotate_llm(q), ov), "hybrid-ai"
    res["custom_criteria"] = {f: {"op": op, "value": v} for f, (op, v) in ov.items()}
    res["mode"] = used
    res["ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return res


@app.post("/api/context-war")
def context_war(case: CaseIn, mode: str = Query(DEFAULT_MODE), explain: bool = Query(False)):
    res = solve(case, mode)
    if explain:
        return res
    return {"decision": res["decision"], "evidence": res["evidence"]}


def score(decision: str, evidence: list[str], expected: dict) -> dict:
    dec_pts = 40 if decision == expected["decision"] else 0
    if len(evidence) != len(set(evidence)) or not (1 <= len(evidence) <= 5):
        return {"total": 0, "decision": 0, "evidence": 0, "valid": False}
    best = 0.0
    for exp in expected["evidence"]:
        match = len(set(evidence) & set(exp))
        best = max(best, 120 * match / (len(evidence) + len(exp)))
    return {"total": round(dec_pts + best, 1), "decision": dec_pts, "evidence": round(best, 1), "valid": True}


class ScoreIn(BaseModel):
    decision: str
    evidence: list[str]
    expected: dict


@app.post("/api/score")
def score_ep(body: ScoreIn):
    return score(body.decision, body.evidence, body.expected)


@app.get("/api/samples")
def list_samples():
    return {"presets": [{"name": k, **v} for k, v in samples.PRESETS.items()], "scenarios": samples.SCENARIOS}


@app.get("/api/samples/{name}")
def get_sample(name: str, seed: int = 7):
    if name == "random":
        import random
        return samples.generate(None, seed=random.randint(0, 10**6))
    if name != "demo" and name not in samples.SCENARIOS:
        return JSONResponse({"error": "unknown sample"}, status_code=404)
    return samples.preset(name, seed)


@app.post("/api/upload")
async def upload(request: Request, filename: str = Query("")):
    """Raw file bytes in the body (no multipart): returns {question, documents} parsed from it."""
    data = await request.body()
    try:
        case = extract.extract_case(filename, data)
    except extract.ExtractError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    return {"filename": filename, **case}


@app.get("/api/health")
def health():
    return {"ok": True, "default_mode": DEFAULT_MODE, "ai": llm.status(), "ml": ml.info()}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC), name="static")
