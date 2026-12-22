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
        ("back pain for 1 year", [52.0]),
        ("two years of knee pain", [104.0]),
        ("1.5 yrs", [78.0]),
        ("a 2-year history", [104.0]),
        ("fifteen weeks", [15.0]),
        ("thirteen weeks", [13.0]),
        ("PT for thirty days", [4.29]),
        ("seen often weeks apart", []),
        ("physical therapy for 2-8 weeks", [2.0]),
        ("six to eight weeks", [6.0]),
        ("half: 1/2 week", [0.5]),
        ("a .5-week course", [0.5]),
        ("twenty-one weeks", [21.0]),
        ("-6 weeks", []),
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


def test_years_count_toward_a_duration_minimum():
    from ontheclock.text import duration_for_keyword

    # Before years were read, this returned None and a correct "met" for a
    # 6-week minimum was shown to the reviewer as unverified.
    text = "Completed physical therapy for 1 year without lasting relief"
    assert duration_for_keyword(text, PT) == 52.0


def test_a_frequency_is_not_read_as_a_duration():
    from ontheclock.text import duration_for_keyword

    # "twice a week" says how often, not how long.
    text = "physical therapy twice a week for 8 weeks"
    assert duration_for_keyword(text, PT) == 8.0
