"""Optional LLM annotator (Gemini or Claude).

The LLM reads the whole packet and returns, per record, a structured annotation
(kind, official?, draft/final, which records it replaces, extracted facts and criteria).
The deterministic resolver in engine.py then makes the decision, so the LLM never
picks the answer directly - it only turns messy prose into structured data.

Provider: Gemini when GEMINI_API_KEY (or GOOGLE_API_KEY) is set - via env or a `.env` file in the
project root - otherwise Claude when the `anthropic` package is installed and credentials are available.
Force one with CONTEXT_WAR_PROVIDER=gemini|claude. Any failure falls back to the rule annotator.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .engine import FIELDS, Doc, annotate_rules


def _load_dotenv() -> None:
    """Read KEY=VALUE lines from <project>/.env without overriding real env vars."""
    env = Path(__file__).resolve().parent.parent / ".env"
    if not env.is_file():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

GEMINI_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
PROVIDER = os.environ.get("CONTEXT_WAR_PROVIDER", "gemini" if GEMINI_KEY else "claude").lower()
MODEL = os.environ.get("CONTEXT_WAR_MODEL") or ("gemini-2.5-flash" if PROVIDER == "gemini" else "claude-opus-5-5")

SYSTEM = """You annotate records for a campus placement office. You never decide eligibility yourself.
For every record return exactly one annotation:
- kind: policy (eligibility rules for a drive), record (official fact about a student), correction
  (official fix to an earlier record or policy), message (chat, email, rumour, self-reported claim), other.
- official: false for anything unverified, self-reported, forwarded or hearsay, even if it quotes numbers.
- status: "draft" for draft/proposed/tentative policies, otherwise "final".
- supersedes: IDs of records this one explicitly replaces or corrects (empty list if none).
- facts: student facts stated as current values (use the corrected value, not the old one).
- criteria: policy requirements. op is one of >=, >, <=, <, in. For branch or graduation year use "in"
  with a comma-separated value.
Fields: cgpa, backlogs (active backlogs), attendance (%), class10 (%), class12 (%), branch, grad_year."""

SCHEMA = {
    "type": "object",
    "properties": {
        "records": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "kind": {"type": "string", "enum": ["policy", "record", "correction", "message", "other"]},
                    "official": {"type": "boolean"},
                    "status": {"type": "string", "enum": ["draft", "final"]},
                    "supersedes": {"type": "array", "items": {"type": "string"}},
                    "facts": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"field": {"type": "string", "enum": FIELDS}, "value": {"type": "string"}},
                        "required": ["field", "value"], "additionalProperties": False}},
                    "criteria": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"field": {"type": "string", "enum": FIELDS},
                                       "op": {"type": "string", "enum": [">=", ">", "<=", "<", "in"]},
                                       "value": {"type": "string"}},
                        "required": ["field", "op", "value"], "additionalProperties": False}},
                },
                "required": ["id", "kind", "official", "status", "supersedes", "facts", "criteria"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["records"],
    "additionalProperties": False,
}

_client = None
_status = {"available": None, "error": None}


def _get_client():
    global _client
    if _client is None:
        import anthropic  # noqa: F401  (ImportError -> AI disabled)
        _client = anthropic.Anthropic()
    return _client


def _gemini_schema(node):
    """Gemini's responseSchema is an OpenAPI subset: drop keys it rejects."""
    if isinstance(node, dict):
        return {k: _gemini_schema(v) for k, v in node.items() if k != "additionalProperties"}
    if isinstance(node, list):
        return [_gemini_schema(v) for v in node]
    return node


def _ask_gemini(question: str, packet: str) -> dict:
    import httpx

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": f"Question: {question}\n\nRecords:\n{packet}"}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": _gemini_schema(SCHEMA),
        },
    }
    r = httpx.post(url, json=body, headers={"x-goog-api-key": GEMINI_KEY}, timeout=120)
    if r.status_code != 200:
        try:
            msg = r.json()["error"]["message"]
        except Exception:
            msg = r.text[:200]
        raise RuntimeError(f"Gemini HTTP {r.status_code}: {msg}")
    data = r.json()
    cands = data.get("candidates") or []
    if not cands:
        raise RuntimeError(f"Gemini returned no answer ({data.get('promptFeedback', {}).get('blockReason', 'unknown')})")
    text = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
    return json.loads(text)


def _ask_claude(question: str, packet: str) -> dict:
    client = _get_client()
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": f"Question: {question}\n\nRecords:\n{packet}"}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("model declined the request")
    return json.loads("".join(b.text for b in resp.content if b.type == "text"))


def available() -> bool:
    if _status["available"] is None and PROVIDER == "gemini":
        if GEMINI_KEY:
            _status["available"] = True
        else:
            _status["available"], _status["error"] = False, "GEMINI_API_KEY not set"
    if _status["available"] is None:
        try:
            import anthropic  # noqa: F401
            _status["available"] = True
        except Exception as e:  # pragma: no cover
            _status["available"], _status["error"] = False, f"anthropic package not installed ({e.__class__.__name__})"
    return bool(_status["available"])


def status() -> dict:
    available()
    return {"available": _status["available"], "provider": PROVIDER, "model": MODEL, "error": _status["error"]}


def _val(field: str, v: str):
    v = v.strip()
    if field in ("branch",):
        return v.upper()
    try:
        f = float(v.rstrip("%"))
        return int(f) if field in ("backlogs", "grad_year") else f
    except ValueError:
        return v


def annotate_llm(question: str):
    """Return an annotator function bound to the question (falls back to rules on any error)."""

    def _annotate(docs: list[Doc]) -> None:
        annotate_rules(docs)  # baseline + ML probabilities, kept if the LLM fails
        try:
            packet = "\n".join(f"[{d.id}] {d.text}" for d in docs)
            ask = _ask_gemini if PROVIDER == "gemini" else _ask_claude
            data = ask(question, packet)
        except Exception as e:
            _status["error"] = f"{e.__class__.__name__}: {e}"[:300]
            for d in docs:
                d.kind_source += " (AI unavailable)"
            return
        _status["error"] = None
        by_id = {d.id: d for d in docs}
        for r in data.get("records", []):
            d = by_id.get(r.get("id"))
            if not d:
                continue
            d.kind = r["kind"]
            d.official = bool(r["official"]) and r["kind"] != "message"
            d.status = r["status"]
            d.supersedes = [s for s in r["supersedes"] if s in by_id and s != d.id]
            d.facts = {f["field"]: _val(f["field"], f["value"]) for f in r["facts"]} if d.kind != "policy" else {}
            crit = {}
            if d.kind == "policy":
                for c in r["criteria"]:
                    v = [_val(c["field"], x) for x in c["value"].split(",")] if c["op"] == "in" else _val(c["field"], c["value"])
                    crit[c["field"]] = (c["op"], v)
            d.criteria = crit
            d.kind_source, d.kind_conf = PROVIDER, 1.0

    return _annotate
