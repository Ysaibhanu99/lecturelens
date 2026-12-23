import pytest

from core.llm.validate import validate


@pytest.mark.parametrize("labels", [[], ["[C1]", "[C2]"], "[C1]", None, ["C1"]])
def test_reject_entire_answer_if_any_claim_lacks_valid_citations(labels):
    with pytest.raises(ValueError):
        validate([{"text": "First", "citations": ["[C1]"]},
                  {"text": "Second", "citations": labels}], {"[C1]": "source"})
