import pymupdf
import pytest

from core.ingest.pdf_text import extract_pages


def test_blank_page_is_retained(tmp_path):
    path = tmp_path / "slides.pdf"
    with pymupdf.open() as document:
        document.new_page()
        document.new_page().insert_text((72, 72), "Example slide about Python exceptions.")
        document.save(path)
    assert extract_pages(path) == ["", "Example slide about Python exceptions."]


def test_rejects_disguised_text(tmp_path):
    path = tmp_path / "fake.pdf"
    path.write_text("Plain text", encoding="utf-8")
    with pytest.raises(ValueError, match="content does not match"):
        extract_pages(path)
