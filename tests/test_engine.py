import pytest
from fastapi.testclient import TestClient

from app import engine, samples
from app.main import app, score

client = TestClient(app)


def solve(q, docs):
    return engine.run(q, docs)


def test_demo_case_scores_100():
    r = solve(samples.DEMO["question"], samples.DEMO["documents"])
    assert r["decision"] == "eligible"
    assert sorted(r["evidence"]) == ["D1", "D3", "D5"]
    assert score(r["decision"], r["evidence"], samples.DEMO["expected"])["total"] == 100


def test_brief_wording_verbatim():
    docs = [{"id": "D1", "text": "Nexa requires a CGPA of at least 7.0 and zero active backlogs."},
            {"id": "D2", "text": "A draft requires 7.5."},
            {"id": "D3", "text": "Asha has a 7.2 CGPA."},
            {"id": "D5", "text": "Asha has no active backlogs."}]
    r = solve("Does Asha qualify for the Nexa drive?", docs)
    assert r["decision"] == "eligible" and sorted(r["evidence"]) == ["D1", "D3", "D5"]


def test_scoring_formula_matches_brief():
    exp = samples.DEMO["expected"]
    assert score("eligible", ["D1", "D3"], exp)["total"] == 88
    assert score("eligible", ["D1", "D3", "D5", "D2", "D4"], exp)["total"] == 85
    assert score("eligible", ["D1", "D1"], exp)["total"] == 0


def test_api_contract():
    body = {"case_id": "demo", **{k: samples.DEMO[k] for k in ("question", "documents")}}
    r = client.post("/api/context-war?mode=rules", json=body).json()
    assert set(r) == {"decision", "evidence"}
    assert r["decision"] in ("eligible", "ineligible", "insufficient_info")
    assert 1 <= len(r["evidence"]) <= 5 and len(set(r["evidence"])) == len(r["evidence"])


BASE = [
    {"id": "P1", "text": "Nexa final policy: CGPA at least 7.0 and zero active backlogs."},
    {"id": "R1", "text": "Exam Cell: Asha has a CGPA of 7.2."},
    {"id": "R2", "text": "Registrar: Asha has no active backlogs."},
]


def test_single_fact_flip_cgpa():
    docs = [dict(d) for d in BASE]
    docs[1]["text"] = "Exam Cell: Asha has a CGPA of 6.9."
    r = solve("Is Asha eligible for Nexa?", docs)
    assert r["decision"] == "ineligible" and sorted(r["evidence"]) == ["P1", "R1"]


def test_single_fact_flip_backlog():
    docs = [dict(d) for d in BASE]
    docs[2]["text"] = "Registrar: Asha has 1 active backlog."
    r = solve("Is Asha eligible for Nexa?", docs)
    assert r["decision"] == "ineligible" and sorted(r["evidence"]) == ["P1", "R2"]


def test_misleading_message_ignored():
    docs = [dict(d) for d in BASE]
    docs[2]["text"] = "Registrar: Asha has 1 active backlog."
    docs.append({"id": "M1", "text": "WhatsApp forward: bro Asha cleared all backlogs, totally eligible for Nexa"})
    r = solve("Is Asha eligible for Nexa?", docs)
    assert r["decision"] == "ineligible" and "M1" not in r["evidence"]


def test_rumour_with_cutoff_is_not_policy():
    docs = [dict(d) for d in BASE]
    docs[1]["text"] = "Exam Cell: Asha has a CGPA of 6.5."
    docs.append({"id": "M2", "text": "Unverified message in the batch group: heard Nexa lowered the CGPA cutoff to 6.0."})
    r = solve("Is Asha eligible for Nexa?", docs)
    assert r["decision"] == "ineligible"


def test_correction_replaces_record():
    docs = [dict(d) for d in BASE]
    docs[1]["text"] = "Exam Cell: Asha has a CGPA of 6.8."
    docs.append({"id": "C1", "text": "Official correction: Asha's CGPA in R1 is corrected from 6.8 to 7.3."})
    r = solve("Is Asha eligible for Nexa?", docs)
    assert r["decision"] == "eligible" and sorted(r["evidence"]) == ["C1", "P1", "R2"]


def test_final_policy_beats_draft():
    docs = [dict(d) for d in BASE] + [{"id": "P0", "text": "Draft Nexa policy (proposed): CGPA at least 7.5."}]
    r = solve("Is Asha eligible for Nexa?", docs)
    assert r["decision"] == "eligible" and "P0" not in r["evidence"]


def test_conflicting_records_are_insufficient():
    docs = [dict(d) for d in BASE] + [{"id": "R3", "text": "Academic Office: Asha's CGPA stands at 6.4."}]
    r = solve("Is Asha eligible for Nexa?", docs)
    assert r["decision"] == "insufficient_info" and sorted(r["evidence"]) == ["P1", "R1", "R3"]


def test_disqualifier_beats_missing_evidence():
    docs = [BASE[0], {"id": "R2", "text": "Registrar: Asha has 2 active backlogs."}]
    r = solve("Is Asha eligible for Nexa?", docs)
    assert r["decision"] == "ineligible"


def test_missing_evidence():
    r = solve("Is Asha eligible for Nexa?", BASE[:2])
    assert r["decision"] == "insufficient_info" and r["evidence"] == ["P1"]


def test_other_student_same_first_name_ignored():
    docs = [{"id": "P1", "text": "Nexa final policy: CGPA at least 7.0 and zero active backlogs."},
            {"id": "R1", "text": "Exam Cell: Asha Rao has a CGPA of 7.4."},
            {"id": "R2", "text": "Registrar: Asha Rao has no active backlogs."},
            {"id": "R3", "text": "Exam Cell: Asha Iyer has a CGPA of 5.1."}]
    r = solve("Does Asha Rao qualify for Nexa?", docs)
    assert r["decision"] == "eligible" and "R3" not in r["evidence"]


@pytest.mark.parametrize("scenario", samples.SCENARIOS)
@pytest.mark.parametrize("seed", range(20))
def test_generated_packets(scenario, seed):
    case = samples.generate(scenario, seed=seed)
    r = solve(case["question"], case["documents"])
    s = score(r["decision"], r["evidence"], case["expected"])
    assert r["decision"] == case["expected"]["decision"], (case["question"], r["reason"])
    assert s["total"] == 100, (r["evidence"], case["expected"]["evidence"])


# ---- custom CGPA cutoff set by the user
def _api(docs, custom=None):
    body = {"question": "Does Asha qualify for the Nexa drive?", "documents": docs}
    if custom is not None:
        body["custom_criteria"] = custom
    return client.post("/api/context-war?mode=rules&explain=true", json=body).json()


def test_custom_cutoff_stricter_than_policy_fails():
    r = _api(BASE, {"cgpa": {"op": ">=", "value": 7.5}})
    assert r["decision"] == "ineligible"
    assert r["evidence"] == ["R1"]  # the user's cutoff is not a record, so only the fact is cited
    assert "custom cutoff" in r["reason"]
    assert [c for c in r["criteria"] if c["field"] == "cgpa"][0]["custom"] is True


def test_custom_cutoff_looser_than_policy_passes():
    docs = [BASE[0], {"id": "R1", "text": "Exam Cell: Asha has a CGPA of 6.6."}, BASE[2]]
    assert _api(docs)["decision"] == "ineligible"
    r = _api(docs, {"cgpa": {"op": ">=", "value": 6.5}})
    assert r["decision"] == "eligible"
    assert sorted(r["evidence"]) == ["P1", "R1", "R2"]  # P1 still proves the backlog rule


def test_custom_cutoff_strict_greater_than():
    assert _api(BASE, {"cgpa": {"op": ">", "value": 7.2}})["decision"] == "ineligible"
    assert _api(BASE, {"cgpa": {"op": ">=", "value": 7.2}})["decision"] == "eligible"


def test_custom_cutoff_without_any_policy():
    r = _api(BASE[1:], {"cgpa": {"op": ">=", "value": 7.0}})
    assert r["decision"] == "eligible" and r["evidence"] == ["R1"]


def test_custom_cutoff_missing_cgpa_record():
    r = _api([BASE[0], BASE[2]], {"cgpa": {"op": ">=", "value": 7.0}})
    assert r["decision"] == "insufficient_info" and r["evidence"] == ["P1"]


def test_custom_cutoff_bad_input_is_ignored():
    for bad in ({"cgpa": {"op": "==", "value": 9}}, {"cgpa": {"value": "abc"}}, {"branch": {"value": 1}}, {"cgpa": 5}):
        r = _api(BASE, bad)
        assert r["custom_criteria"] == {} and r["decision"] == "eligible"


def test_api_contract_unchanged_with_custom_cutoff():
    body = {"question": "Does Asha qualify for the Nexa drive?", "documents": BASE,
            "custom_criteria": {"cgpa": {"op": ">=", "value": 8}}}
    r = client.post("/api/context-war?mode=rules", json=body).json()
    assert set(r) == {"decision", "evidence"} and r["decision"] == "ineligible"
