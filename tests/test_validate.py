import pytest

from core.llm.validate import validate


@pytest.mark.parametrize("evidence", [{}, {"[C1]": "source", "[C2]": "source"}, "[C1]", None,
                                      {"C1": "source"}, {"[C1]": "invented"}, {"[C1]": " "}])
def test_reject_entire_answer_if_any_claim_lacks_valid_citations(evidence):
    with pytest.raises(ValueError):
        validate([{"text": "First", "evidence": {"[C1]": "source"}},
                  {"text": "Second", "evidence": evidence}], {"[C1]": "source"})


def test_multi_source_claim_requires_matching_numbers_and_real_quotes():
    passages = {"[C1]": "Room 731", "[C2]": "Monday at noon"}
    claim = {"text": "Room 731 on Monday.", "evidence": {"[C1]": "Room 731", "[C2]": "Monday"}}
    assert validate([claim], passages)["answer"][0]["citations"] == list(passages)
    for text in ("Room 73 on Monday.", "Room 731 [C9]", "Room 731 costs 50%."):
        with pytest.raises(ValueError):
            validate([{**claim, "text": text}], passages)
    with pytest.raises(ValueError):
        validate([{"text": "Room 73", "evidence": {"[C1]": "Room 73"}}], passages)


@pytest.mark.parametrize("source,quote", [("The operation is unsafe.", "safe"),
                                          ("The action cannot run.", "can"),
                                          ("The ratio is 50%; value 50 exists.", "ratio is 50"),
                                          ("The temperature is -5; value 5 exists.", "5; value")])
def test_citation_cannot_cut_through_a_word_or_numeric_token(source, quote):
    with pytest.raises(ValueError):
        validate([{"text": "A claim.", "evidence": {"[C1]": quote}}], {"[C1]": source})


def test_exact_quote_keeps_spacing_punctuation_and_code():
    claim = {"text": "Call int(x).", "evidence": {"[C1]": "use int(x)"}}
    assert validate([claim], {"[C1]": "First, use\nint(x)."})["answer"][0]["citations"] == ["[C1]"]
