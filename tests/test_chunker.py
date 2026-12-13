import pytest

from core.ingest.chunker import Chunk, pdf_chunks, video_chunks
from core.settings import ImportSettings

DEFAULTS = ImportSettings()


def test_video_uses_whole_phrases_and_overlap():
    phrases = [{"start": i, "end": i + 5, "text": f"Word  {i}."} for i in range(0, 130, 5)]
    chunks = video_chunks(phrases, DEFAULTS)
    assert chunks[0].start_sec == 0 and chunks[-1].end_sec == 130
    for chunk in chunks:
        assert chunk.page_no is None
        assert 30 <= chunk.end_sec - chunk.start_sec <= 60
        assert chunk.text == " ".join(f"Word {i}." for i in range(chunk.start_sec, chunk.end_sec, 5))
    for left, right in zip(chunks, chunks[1:]):
        assert left.end_sec - right.start_sec == 10


@pytest.mark.parametrize("length", [61, 63, 97, 134])
def test_share_phrases_to_avoid_a_short_tail(length):
    phrases = [{"start": i, "end": i + 1, "text": str(i)} for i in range(length)]
    chunks = video_chunks(phrases, DEFAULTS)
    assert all(30 <= c.end_sec - c.start_sec <= 60 for c in chunks)
    assert chunks[-1].end_sec == length
    assert chunks[-2].end_sec - chunks[-1].start_sec == 10


def test_silence_and_overlong_phrases_are_never_cut():
    phrases = [{"start": 0, "end": 5, "text": "Hi"},
               {"start": 100, "end": 166, "text": "Long phrase"},
               {"start": 170, "end": 174, "text": "End"}]
    assert video_chunks(phrases, DEFAULTS) == [
        Chunk("Hi", 0, 5), Chunk("Long phrase", 100, 166), Chunk("End", 170, 174)]
    with pytest.raises(ValueError):
        video_chunks(phrases[::-1], DEFAULTS)


def test_pdf_keeps_page_numbers_and_paragraphs():
    settings = ImportSettings(min_chars=10, max_chars=20)
    pages = ["short", "First  paragraph.\n\nSecond paragraph.", "1234567890", "a" * 41]
    assert pdf_chunks(pages, settings) == [
        Chunk("First paragraph.", page_no=2), Chunk("Second paragraph.", page_no=2),
        Chunk("1234567890", page_no=3), Chunk("a" * 20, page_no=4),
        Chunk("a" * 20, page_no=4), Chunk("a", page_no=4)]
    with pytest.raises(ValueError, match="no text layer; scanned PDFs are not supported"):
        pdf_chunks(["", "header"], DEFAULTS)
