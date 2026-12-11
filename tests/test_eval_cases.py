"""The labeled cases are data; check them like code."""

from ontheclock import criteria
from ontheclock.evaluation import load_cases


def test_case_count_and_unique_ids():
    cases = load_cases()
    assert len(cases) == 24
    assert len({c["case_id"] for c in cases}) == 24


def test_every_case_labels_every_criterion_of_its_service():
    for case in load_cases():
        ids = {c.id for c in criteria.load(case["service"]).criteria}
        assert set(case["gold"]) == ids, case["case_id"]


def test_anchors_are_in_the_note_and_statuses_are_valid():
    for case in load_cases():
        for cid, g in case["gold"].items():
            assert g["status"] in ("met", "not_met", "not_found")
            if g["status"] == "not_found":
                assert g["anchor"] is None, (case["case_id"], cid)
            else:
                assert g["anchor"] and g["anchor"] in case["note"], (case["case_id"], cid)


def test_label_mix_is_not_trivial():
    statuses = [g["status"] for c in load_cases() for g in c["gold"].values()]
    assert statuses.count("met") < len(statuses) * 0.75
    assert statuses.count("not_met") >= 12
    assert statuses.count("not_found") >= 4
