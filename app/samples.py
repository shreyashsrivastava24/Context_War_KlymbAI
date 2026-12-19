"""Synthetic packet generator.

Produces realistic 30-record cases with a known answer, used for
  * training the ML record classifier (ml.py)
  * adversarial tests (outdated policy, misleading message, one-fact flips)
  * the website's scenario presets
Ground truth is computed here from the scenario definition, independent of the engine.
"""
from __future__ import annotations

import random

FIRST = ["Asha", "Ravi", "Meera", "Kabir", "Ishaan", "Tara", "Neel", "Zoya", "Arjun", "Diya", "Vikram", "Anaya",
         "Rohan", "Sana", "Dev", "Kiara", "Aditya", "Nisha", "Farhan", "Leela"]
LAST = ["Rao", "Mehta", "Iyer", "Kapoor", "Sharma", "Das", "Nair", "Khan", "Verma", "Bose", "Pillai", "Gill"]
COMPANIES = ["Nexa", "Orbitron", "Quillsoft", "Helix Labs", "Strata", "Lumen Analytics", "Bluefin", "Corvid",
             "Tessera", "Kinetic Systems", "Pinecrest", "Vantage"]

# ---------------------------------------------------------------- text templates
POLICY_FINAL = [
    "{co} campus drive - FINAL eligibility policy. Candidates must have a CGPA of at least {cg} and {bl}.",
    "Placement Office notice (approved): {co} requires a minimum CGPA of {cg} and {bl}.",
    "Official criteria for the {co} drive: CGPA {cg} or above; {bl}.",
    "{co} recruitment - final policy confirmed by the Training & Placement Cell. Eligibility: CGPA at least {cg}, {bl}.",
    "{co} requires a CGPA of at least {cg} and {bl}.",
]
POLICY_FINAL_REPL = [
    "{co} drive - FINAL policy. This replaces the draft {ref}. Required: CGPA at least {cg} and {bl}.",
    "Approved {co} eligibility (supersedes draft {ref}): minimum CGPA {cg}; {bl}.",
]
POLICY_DRAFT = [
    "DRAFT - {co} eligibility (proposed, not final): CGPA of at least {cg} and {bl}.",
    "Proposed criteria for {co}, for discussion only: minimum CGPA {cg}, {bl}.",
    "Tentative {co} policy draft: candidates should have CGPA {cg} or above and {bl}.",
]
BL_RULE = {0: ["zero active backlogs", "no active backlogs", "no active backlogs allowed"],
           1: ["at most 1 active backlog", "no more than 1 active backlog"]}
ATT_RULE = " Attendance of at least {att}% is also required."

REC_CGPA = [
    "Exam Cell record: {name} - CGPA {v} (as of semester 7).",
    "Official transcript summary for {name}: cumulative CGPA {v}.",
    "Academic Office: {name}'s current CGPA stands at {v}.",
    "Registrar record - {name}, B.Tech: CGPA {v}.",
    "{name} has a {v} CGPA.",
    "{name}'s CGPA is {v}.",
]
REC_BL = {
    0: ["Exam Cell record: {name} has no active backlogs.",
        "Registrar: {name} - active backlogs: 0.",
        "Academic Office confirms {name} has zero active backlogs; one earlier backlog was cleared in semester 4.",
        "{name} has no active backlogs."],
    1: ["Exam Cell record: {name} has 1 active backlog (Signals & Systems).",
        "Registrar: {name} - active backlogs: 1.",
        "Academic Office: {name} currently has one active backlog pending."],
    2: ["Exam Cell record: {name} has 2 active backlogs.", "Registrar: {name} - active backlogs: 2."],
}
REC_BOTH = "Official transcript for {name}: CGPA {v}, {bl_text}."
REC_ATT = ["Attendance register (Academic Office): {name} - attendance {v}%.",
           "Official attendance record: {name} has {v}% attendance this year."]
CORR_CGPA = [
    "Official correction from the Exam Cell: {name}'s CGPA in {ref} is corrected from {old} to {new}.",
    "Erratum (Registrar): record {ref} had an error. {name}'s CGPA should read {new}, not {old}.",
]
CORR_BL = [
    "Official correction (Exam Cell): {ref} is amended - {name}'s active backlogs corrected from {old} to {new}.",
    "Registrar erratum for {ref}: {name} active backlogs: {new} (earlier entry of {old} was wrong).",
]
MSG = [
    "WhatsApp forward: bro {name} told me all backlogs are cleared, they are definitely eligible for {co} lol",
    "Unverified message in the batch group: heard {co} lowered the CGPA cutoff to 6.0 for everyone.",
    "Chat message from a friend: I think {name}'s CGPA is like 8.5 now, apparently it got updated.",
    "Forwarded email (student, unofficial): {name} claims the {co} drive has no backlog rule this year.",
    "Senior said on Instagram that {co} only checks 10th marks, guys don't worry about CGPA.",
]
NOTICE = [
    "Notice: the pre-placement talk for {co} is scheduled in the main auditorium at 10 AM.",
    "Hostel office notice: mess timings change from Monday.",
    "Library notice: return all books before the semester break.",
    "{co} has shared a company brochure; roles include SDE and Data Analyst.",
    "Reminder: carry your college ID card to every interview round.",
    "Sports committee: inter-department cricket finals on Friday.",
    "Placement Office: resume submission portal closes Thursday 6 PM.",
    "Alumni talk on careers in product management this weekend.",
]


def _bl_text(n: int) -> str:
    return "no active backlogs" if n == 0 else f"{n} active backlog{'s' if n > 1 else ''}"


class Builder:
    def __init__(self, rng: random.Random):
        self.rng = rng
        self.docs: list[dict] = []
        self.labels: dict[str, str] = {}

    def add(self, text: str, kind: str) -> str:
        did = f"D{len(self.docs) + 1}"
        self.docs.append({"id": did, "text": text})
        self.labels[did] = kind
        return did

    def fmt(self, tpl: str, **kw) -> str:
        return tpl.format(**kw)


def _policy_text(rng, co, cg, bl_max, final=True, ref=None, att=None):
    pool = (POLICY_FINAL_REPL if ref else POLICY_FINAL) if final else POLICY_DRAFT
    t = rng.choice(pool).format(co=co, cg=cg, bl=rng.choice(BL_RULE[bl_max]), ref=ref)
    if att:
        t += ATT_RULE.format(att=att)
    return t


SCENARIOS = ["eligible", "ineligible_cgpa", "ineligible_backlog", "outdated_policy_pass", "outdated_policy_fail",
             "misleading_message", "correction_flip_pass", "correction_flip_fail", "conflict", "missing",
             "attendance_fail", "combined_record"]


def generate(scenario: str | None = None, seed: int | None = None, size: int = 30) -> dict:
    rng = random.Random(seed)
    scenario = scenario or rng.choice(SCENARIOS)
    first, last = rng.choice(FIRST), rng.choice(LAST)
    name = f"{first} {last}"
    co = rng.choice(COMPANIES)
    other_cos = [c for c in COMPANIES if c != co]
    cut = rng.choice([6.5, 7.0, 7.5, 8.0])
    bl_max = 0 if rng.random() < 0.75 else 1
    b = Builder(rng)
    slots: list = []  # (text, kind, tag) placed later in shuffled order
    expected: list[list[str]] = []

    def ok_cg():
        return round(cut + rng.choice([0.1, 0.3, 0.6, 1.0]), 1)

    def bad_cg():
        return round(cut - rng.choice([0.1, 0.3, 0.7]), 1)

    att = None
    # describe the relevant records as (tag, text, kind); tags used for answer ids
    rel: list[tuple[str, str, str]] = []
    decision = "eligible"

    def pol(final=True, c=cut, ref=None, a=None):
        return _policy_text(rng, co, c, bl_max, final, ref, a)

    if scenario in ("eligible", "ineligible_cgpa", "ineligible_backlog", "attendance_fail", "misleading_message"):
        rel.append(("P", pol(a=(att := 75) if scenario == "attendance_fail" else None), "policy"))
        cg = bad_cg() if scenario == "ineligible_cgpa" else ok_cg()
        bl = (bl_max + 1) if scenario in ("ineligible_backlog", "misleading_message") else 0
        rel.append(("C", rng.choice(REC_CGPA).format(name=name, v=cg), "record"))
        rel.append(("B", rng.choice(REC_BL[bl]).format(name=name), "record"))
        if scenario == "attendance_fail":
            rel.append(("A", rng.choice(REC_ATT).format(name=name, v=rng.choice([62, 68, 71])), "record"))
            decision, expected = "ineligible", [["P", "A"]]
        elif scenario == "ineligible_cgpa":
            decision, expected = "ineligible", [["P", "C"]]
        elif scenario in ("ineligible_backlog", "misleading_message"):
            decision, expected = "ineligible", [["P", "B"]]
            if scenario == "misleading_message":
                rel.append(("M", MSG[0].format(name=first, co=co), "message"))
                rel.append(("M2", MSG[1].format(name=first, co=co), "message"))
        else:
            expected = [["P", "C", "B"]]
    elif scenario == "combined_record":
        rel.append(("P", pol(), "policy"))
        rel.append(("T", REC_BOTH.format(name=name, v=ok_cg(), bl_text=_bl_text(0)), "record"))
        expected = [["P", "T"]]
    elif scenario in ("outdated_policy_pass", "outdated_policy_fail"):
        cg = ok_cg()
        if scenario == "outdated_policy_pass":  # draft is stricter, final is satisfied
            rel.append(("DR", pol(final=False, c=round(cg + 0.5, 1)), "policy"))
            rel.append(("P", pol(), "policy"))
            expected = [["P", "C", "B"]]
        else:  # draft is lenient, final is stricter and fails
            rel.append(("DR", pol(final=False, c=round(cg - 1.0, 1)), "policy"))
            cut_hi = round(cg + 0.4, 1)
            rel.append(("P", _policy_text(rng, co, cut_hi, bl_max, True), "policy"))
            decision, expected = "ineligible", [["P", "C"]]
        rel.append(("C", rng.choice(REC_CGPA).format(name=name, v=cg), "record"))
        rel.append(("B", rng.choice(REC_BL[0]).format(name=name), "record"))
    elif scenario in ("correction_flip_pass", "correction_flip_fail"):
        rel.append(("P", pol(), "policy"))
        good, bad = ok_cg(), bad_cg()
        old, new = (bad, good) if scenario == "correction_flip_pass" else (good, bad)
        rel.append(("C", rng.choice(REC_CGPA).format(name=name, v=old), "record"))
        rel.append(("X", "@CORR", "correction"))  # filled after ids are known
        rel.append(("B", rng.choice(REC_BL[0]).format(name=name), "record"))
        if scenario == "correction_flip_pass":
            expected = [["P", "X", "B"]]
        else:
            decision, expected = "ineligible", [["P", "X"]]
        corr_args = {"old": old, "new": new}
    elif scenario == "conflict":
        rel.append(("P", pol(), "policy"))
        rel.append(("C", rng.choice(REC_CGPA[:2]).format(name=name, v=ok_cg()), "record"))
        rel.append(("C2", rng.choice(REC_CGPA[2:]).format(name=name, v=bad_cg()), "record"))
        rel.append(("B", rng.choice(REC_BL[0]).format(name=name), "record"))
        decision, expected = "insufficient_info", [["P", "C", "C2"]]
    elif scenario == "missing":
        rel.append(("P", pol(), "policy"))
        rel.append(("C", rng.choice(REC_CGPA).format(name=name, v=ok_cg()), "record"))
        decision, expected = "insufficient_info", [["P"]]
    else:
        raise ValueError(f"unknown scenario {scenario}")

    # ---- distractors
    distract: list[tuple[str, str]] = []
    others = [f"{f} {rng.choice(LAST)}" for f in rng.sample([f for f in FIRST if f != first], 8)]
    others.append(f"{first} {rng.choice([l for l in LAST if l != last])}")  # same first name, different person
    for o in others:
        distract.append((rng.choice(REC_CGPA).format(name=o, v=round(rng.uniform(5.5, 9.5), 1)), "record"))
        distract.append((rng.choice(REC_BL[rng.choice([0, 0, 1, 2])]).format(name=o), "record"))
    for c in rng.sample(other_cos, 4):
        distract.append((_policy_text(rng, c, rng.choice([6.0, 6.5, 7.5, 8.5]), rng.choice([0, 1]), rng.random() < 0.7), "policy"))
    for t in rng.sample(NOTICE, 5):
        distract.append((t.format(co=rng.choice([co] + other_cos)), "other"))
    for t in rng.sample(MSG[1:], 2):
        distract.append((t.format(name=rng.choice(others).split()[0], co=rng.choice(other_cos)), "message"))
    rng.shuffle(distract)

    n_fill = max(0, size - len(rel))
    items: list[tuple[str | None, str, str]] = [(tag, txt, k) for tag, txt, k in rel] + \
        [(None, t, k) for t, k in distract[:n_fill]]
    # keep causal order for policies (draft before final) and records before their correction
    head = [x for x in items if x[0] in ("DR", "C")]
    rest = [x for x in items if x not in head]
    rng.shuffle(rest)
    order = head[:]
    for x in rest:
        pos = rng.randint(0, len(order))
        if x[0] in ("P", "X"):  # must come after DR / C
            min_pos = max([i + 1 for i, y in enumerate(order) if y[0] in ("DR", "C")] or [0])
            pos = max(pos, min_pos)
        order.insert(pos, x)

    tag_id: dict[str, str] = {}
    for tag, txt, kind in order:
        if tag == "P" and "DR" in tag_id and rng.random() < 0.5:
            txt = rng.choice(POLICY_FINAL_REPL).format(co=co, cg=_cut_of(txt), bl=rng.choice(BL_RULE[bl_max]),
                                                      ref=tag_id["DR"])
        if txt == "@CORR":
            tpl = rng.choice(CORR_CGPA)
            txt = tpl.format(name=name, ref=tag_id["C"], **corr_args)
        did = b.add(txt, kind)
        if tag:
            tag_id[tag] = did

    exp_ids = [[tag_id[t] for t in s] for s in expected]
    question = rng.choice([
        "Does {name} qualify for the {co} drive?",
        "Is {name} eligible for {co}?",
        "Can {name} sit for the {co} campus placement drive?",
        "Check whether {name} meets the {co} eligibility criteria.",
    ]).format(name=name, co=co)
    return {
        "case_id": f"{scenario}-{seed}",
        "scenario": scenario,
        "question": question,
        "documents": b.docs,
        "expected": {"decision": decision, "evidence": exp_ids},
        "labels": b.labels,
    }


def _cut_of(policy_text: str) -> str:
    import re
    m = re.search(r"CGPA[^\d]{0,30}(\d+(?:\.\d+)?)", policy_text)
    return m.group(1) if m else "7.0"


DEMO = {
    "case_id": "demo",
    "scenario": "demo",
    "question": "Does Asha qualify for the Nexa drive?",
    "documents": [
        {"id": "D1", "text": "Nexa drive - final policy: a CGPA of at least 7.0 and zero active backlogs are required."},
        {"id": "D2", "text": "Draft policy for Nexa (proposed, not final): a CGPA of at least 7.5 is required."},
        {"id": "D3", "text": "Exam Cell record: Asha has a 7.2 CGPA."},
        {"id": "D4", "text": "Notice: Nexa pre-placement talk at 10 AM in the auditorium."},
        {"id": "D5", "text": "Registrar: Asha has no active backlogs."},
    ],
    "expected": {"decision": "eligible", "evidence": [["D1", "D3", "D5"]]},
}

PRESETS = {
    "demo": {"title": "Demo case", "blurb": "The case from the brief: final policy 7.0, draft says 7.5."},
    "outdated_policy_fail": {"title": "Outdated policy", "blurb": "Lenient draft vs a stricter final policy."},
    "misleading_message": {"title": "Misleading message", "blurb": "A WhatsApp forward says backlogs are cleared."},
    "correction_flip_pass": {"title": "Correction flips it", "blurb": "An official correction raises the CGPA."},
    "correction_flip_fail": {"title": "Correction (fail)", "blurb": "A correction lowers the CGPA below cutoff."},
    "conflict": {"title": "Conflicting records", "blurb": "Two official records disagree on CGPA."},
    "missing": {"title": "Missing evidence", "blurb": "No backlog record exists at all."},
    "combined_record": {"title": "One record, two facts", "blurb": "A transcript proves CGPA and backlogs together."},
    "attendance_fail": {"title": "Extra criterion", "blurb": "Policy adds an attendance rule."},
}


def preset(name: str, seed: int = 7) -> dict:
    if name == "demo":
        return DEMO
    return generate(name, seed=seed)
