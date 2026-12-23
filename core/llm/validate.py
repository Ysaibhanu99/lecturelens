"""Validate every claim before returning any generated text."""


def validate(claims, passages):
    if not isinstance(claims, list) or not 1 <= len(claims) <= 6:
        raise ValueError
    answer = []
    for claim in claims:
        text, labels = claim["text"], claim["citations"]
        if (not isinstance(text, str) or not text.strip() or "[" in text or "]" in text
                or not isinstance(labels, list) or not labels
                or any(label not in passages for label in labels)):
            raise ValueError
        answer.append({"text": text.strip(), "citations": list(dict.fromkeys(labels))})
    return {"answer": answer}
