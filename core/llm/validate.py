"""Validate every claim before returning any generated text."""

import re


def numbers(text):
    return set(re.findall(r"-?\d+(?:[.,]\d+)*%?", text))


def validate(claims, passages):
    if not isinstance(claims, list) or not 1 <= len(claims) <= 6:
        raise ValueError
    answer = []
    for claim in claims:
        if not isinstance(claim, dict):
            raise ValueError
        text, evidence = claim.get("text"), claim.get("evidence")
        if (not isinstance(text, str) or not text.strip() or "[" in text or "]" in text
                or not isinstance(evidence, dict) or not evidence):
            raise ValueError
        for label, quote in evidence.items():
            if label not in passages or not isinstance(quote, str) or not quote.strip():
                raise ValueError
            source = passages[label]
            phrase = " ".join(quote.split())
            before = r"(?<!\w)" if re.match(r"\w", phrase) else ""
            after = r"(?!\w)" if re.search(r"\w$", phrase) else ""
            if phrase[0].isdigit():
                before = r"(?<![\w+-])(?<!\d[.,])"
            if phrase[-1].isdigit():
                after = r"(?!\w|%|[.,]\d)"
            if (not re.search(before + re.escape(phrase) + after, " ".join(source.split()))
                    or not numbers(quote) <= numbers(source)):
                raise ValueError
        if not numbers(text) <= numbers(" ".join(evidence.values())):
            raise ValueError
        answer.append({"text": text.strip(), "citations": list(evidence)})
    return {"answer": answer}
