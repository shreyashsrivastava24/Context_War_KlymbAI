"""Tiny ML layer: a multinomial Naive Bayes record classifier (pure Python).

It is trained at start-up on the synthetic packets from samples.py plus a few
hand-written examples, and predicts one of: policy, record, correction, message, other.
The rule engine adds these probabilities to its keyword scores, so the model breaks
ties when keyword cues are weak or contradictory (e.g. a rumour that quotes a CGPA cutoff).
No external dependencies, trains in well under a second.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

CLASSES = ["policy", "record", "correction", "message", "other"]
_EXTRA = [
    ("Eligibility for the drive: minimum CGPA 7 and no backlogs. Final.", "policy"),
    ("Revised eligibility criteria announced by the placement cell for this drive.", "policy"),
    ("Students with 60% in 10th and 12th are eligible to apply.", "policy"),
    ("Marksheet: semester 6 SGPA 7.9, cumulative CGPA 7.6.", "record"),
    ("Attendance register shows 81% for the current academic year.", "record"),
    ("The CGPA printed earlier was wrong; the corrected value is 7.4.", "correction"),
    ("Amendment to the previous record: backlog count updated.", "correction"),
    ("hey did you hear the cutoff changed? someone said 6.5 now", "message"),
    ("lol my cgpa is fine, I am sure I can sit for it", "message"),
    ("The cafeteria will remain closed on Sunday.", "other"),
    ("Interview slots will be shared by email tomorrow.", "other"),
]

_model: dict | None = None


def tokenize(text: str) -> list[str]:
    t = text.lower()
    t = re.sub(r"\b\d+(?:\.\d+)?\b", " <num> ", t)
    t = re.sub(r"\bd\d+\b", " <docref> ", t)
    words = re.findall(r"[a-z<>]+", t)
    return words + [a + "_" + b for a, b in zip(words, words[1:])]


def train(examples: list[tuple[str, str]]) -> dict:
    counts: dict[str, Counter] = defaultdict(Counter)
    prior: Counter = Counter()
    vocab: set = set()
    for text, label in examples:
        toks = tokenize(text)
        counts[label].update(toks)
        prior[label] += 1
        vocab.update(toks)
    total = sum(prior.values())
    return {
        "logprior": {c: math.log((prior[c] + 1) / (total + len(CLASSES))) for c in CLASSES},
        "counts": counts,
        "totals": {c: sum(counts[c].values()) for c in CLASSES},
        "V": len(vocab) + 1,
        "n": total,
    }


def _ensure() -> dict:
    global _model
    if _model is None:
        from . import samples
        ex: list[tuple[str, str]] = list(_EXTRA)
        for i, sc in enumerate(samples.SCENARIOS * 6):
            case = samples.generate(sc, seed=10_000 + i)
            ex += [(d["text"], case["labels"][d["id"]]) for d in case["documents"]]
        _model = train(ex)
    return _model


def predict(text: str) -> dict[str, float]:
    m = _ensure()
    toks = tokenize(text)
    scores = {}
    for c in CLASSES:
        s = m["logprior"][c]
        denom = m["totals"][c] + m["V"]
        cnt = m["counts"][c]
        for tk in toks:
            s += math.log((cnt.get(tk, 0) + 1) / denom)
        scores[c] = s
    mx = max(scores.values())
    exp = {c: math.exp(v - mx) for c, v in scores.items()}
    z = sum(exp.values())
    return {c: round(v / z, 3) for c, v in exp.items()}


def info() -> dict:
    m = _ensure()
    return {"model": "multinomial naive bayes", "classes": CLASSES, "training_docs": m["n"], "vocab": m["V"]}
