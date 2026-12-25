"""The scorer, checked with drafters whose answers we control."""

from ontheclock.adversaries import Oracle, Tamperer
from ontheclock.evaluation import evaluate, load_cases
from ontheclock.extractor import RuleDrafter


def test_oracle_scores_perfectly():
    cases = load_cases()
    rep = evaluate(Oracle(cases), cases)
    assert rep.status_exact == rep.labels == 72
    assert rep.routing_correct == 72
    assert rep.false_met == 0
    assert rep.anchor_hits == rep.anchor_labels


def test_checker_blocks_most_tampered_findings():
    cases = load_cases()
    rep = evaluate(Tamperer(cases), cases)
    wrong_mets = sum(1 for r in rep.rows if r.gold != "met")
    assert wrong_mets > 20
    assert rep.checker_caught >= wrong_mets * 0.9
    assert rep.false_met == wrong_mets - rep.checker_caught


def test_rule_drafter_baseline_is_stable():
    rep = evaluate(RuleDrafter(), load_cases())
    assert rep.quotes_valid == rep.quotes_given
    # 70/72 since the checker reads earlier-episode and newer-result cues
    # (L8, C6); K7 (other knee) and C5 (low Epworth) still need the reviewer.
    assert rep.routing_correct == 70
    assert rep.false_met == 2
