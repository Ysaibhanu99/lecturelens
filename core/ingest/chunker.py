"""Keep source wording and locations intact when splitting lecture material."""

from dataclasses import dataclass
from math import isfinite

from core.settings import ImportSettings


@dataclass(frozen=True)
class Chunk:
    text: str
    start_sec: float | None = None
    end_sec: float | None = None
    page_no: int | None = None


def video_chunks(phrases: list[dict], settings: ImportSettings) -> list[Chunk]:
    """Aim for the middle of the window, rounding overlap to a phrase boundary."""
    if not phrases:
        raise ValueError("No speech detected in video")
    last_start = last_end = 0
    for phrase in phrases:
        start, end = phrase["start"], phrase["end"]
        if not (isfinite(end) and last_start <= start <= end and end >= last_end
                and phrase["text"].strip()):
            raise ValueError("Invalid or unordered transcript phrase")
        last_start, last_end = start, end

    chunks = []
    minimum, maximum = settings.min_seconds, settings.max_seconds
    finish = phrases[-1]["end"]
    first = 0
    while first < len(phrases):
        start = phrases[first]["start"]
        # Leave enough speech for the last window, including its overlap.
        target = min(start + (minimum + maximum) / 2,
                     finish - minimum + settings.overlap_seconds)
        last = first
        while last + 1 < len(phrases):
            next_end = phrases[last + 1]["end"]
            if next_end - start > maximum:
                break
            if finish - start > maximum and phrases[last]["end"] >= max(start + minimum, target):
                break
            last += 1

        end = phrases[last]["end"]
        if end <= start:
            raise ValueError("Transcript window has no duration")
        text = " ".join(p["text"] for p in phrases[first:last + 1])
        chunks.append(Chunk(" ".join(text.split()), start, end))
        if last + 1 == len(phrases):
            break
        following = last + 1
        if not settings.overlap_seconds or phrases[following]["start"] - end >= minimum:
            first = following
            continue
        # Include at least one new phrase even if the next one is very long.
        candidates = (i for i in range(first + 1, following + 1)
                      if phrases[following]["end"] - phrases[i]["start"] <= maximum)
        first = min(candidates, default=following, key=lambda i: (
            finish - phrases[i]["start"] < minimum,
            abs(phrases[i]["start"] - (end - settings.overlap_seconds)),
        ))
    return chunks


def pdf_chunks(pages: list[str], settings: ImportSettings) -> list[Chunk]:
    """Prefer paragraph boundaries, falling back to words on dense pages."""
    chunks = []
    limit = settings.max_chars
    for number, page in enumerate(pages, 1):
        if len(" ".join(page.split())) < settings.min_chars:
            continue
        current = ""
        for paragraph in page.split("\n\n"):
            text = " ".join(paragraph.split())
            if not text:
                continue
            if current and len(current) + 1 + len(text) > limit:
                chunks.append(Chunk(current, page_no=number))
                current = ""
            while len(text) > limit:
                split = text.rfind(" ", 0, limit + 1)
                if split < 1:
                    split = limit
                chunks.append(Chunk(text[:split], page_no=number))
                text = text[split:].lstrip()
            current = (current + " " + text).strip()
        if current:
            chunks.append(Chunk(current, page_no=number))
    if not chunks:
        raise ValueError("PDF has no text layer. LectureLens does not run OCR on scanned pages. "
                         "Use a text-based PDF or add typed notes as a PDF.")
    return chunks
