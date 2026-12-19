# Context War

Evidence agent for a fictional campus placement office. Given a question and ~30 records it returns
`eligible | ineligible | insufficient_info` plus the smallest set (1–5) of record IDs that proves it.

## Run

```powershell
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000 for the website, or call the API:

```
POST /api/context-war            -> {"decision": "...", "evidence": ["D1", ...]}
POST /api/context-war?explain=true   full trace (roles, facts, criteria)
POST /api/context-war?mode=rules|hybrid|ai
```

## How it decides

| Step | What | Tech |
|---|---|---|
| Normalize | list / map / metadata inputs | Python |
| Classify | policy, record, correction, message, other | keyword cues + Naive Bayes (`app/ml.py`), Claude in AI modes (`app/llm.py`) |
| Extract | criteria from policies, facts from records | regex NLP (`app/engine.py`) |
| Resolve | final > draft, correction > record, messages ignored | deterministic |
| Decide | disqualifier → ineligible; missing/conflict → insufficient; else eligible | deterministic |
| Cite | minimal cover, max 5 IDs | greedy set cover |

Claude only turns prose into structured annotations; the decision is always made by code.

## AI modes

`hybrid` (default) runs rules first and asks Claude only for hard packets. It needs the `anthropic`
package and credentials: `ant auth login` (or set `ANTHROPIC_API_KEY`). Without them it silently uses rules + ML.

## Tests

```powershell
python -m pytest -q
```

Covers the demo case, the scoring formula, outdated policies, misleading messages, corrections,
conflicts, missing evidence, same-first-name students, and 240 generated 30-record packets (`app/samples.py`).
