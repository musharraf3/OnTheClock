import pytest

from ontheclock.text import durations_in_weeks, negates_keyword, normalize, sentences


@pytest.mark.parametrize(
    "text,weeks",
    [
        ("8 weeks of PT", [8.0]),
        ("twelve weeks", [12.0]),
        ("for 3 months", [13.0]),
        ("10 days", [1.43]),
        ("6-week course", [6.0]),
        ("2 wks", [2.0]),
        ("no duration here", []),
    ],
)
def test_durations(text, weeks):
    assert durations_in_weeks(text) == weeks


PT = ("physical therapy", "PT")


@pytest.mark.parametrize(
    "text,negated",
    [
        ("Patient has not done physical therapy", True),
        ("declines PT", True),
        ("Twelve weeks of physical therapy without relief", False),
        ("Physical therapy for 3 months with no improvement", False),
        ("No imaging; completed physical therapy", False),
    ],
)
def test_negation_is_anchored_to_the_criterion(text, negated):
    assert negates_keyword(text, PT) is negated


def test_pt_keyword_does_not_match_inside_words():
    assert negates_keyword("Not optimal. Patient did PT", PT) is False


def test_normalize_quotes_dashes_and_space():
    assert normalize("Kellgren–Lawrence  grade “4”") == 'Kellgren-Lawrence grade "4"'


def test_sentences_split_on_semicolons():
    assert sentences("A one; B two. C three") == ["A one", "B two", "C three"]


def test_duration_for_keyword_picks_the_nearest():
    from ontheclock.text import duration_for_keyword

    text = "pain for 9 weeks despite 2 weeks of physical therapy"
    assert duration_for_keyword(text, ("physical therapy",)) == 2
    assert duration_for_keyword(text, ("pain",)) == 9
    assert duration_for_keyword("no numbers here", ("pain",)) is None
