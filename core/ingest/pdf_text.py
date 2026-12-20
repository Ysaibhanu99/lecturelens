"""Extract PDF text locally, retaining empty pages for correct citations."""

from pathlib import Path
from threading import Lock

import pymupdf

# PyMuPDF must not run concurrently in the upload and viewer threads.
_pdf_lock = Lock()


def page_image(path: Path, number: int) -> bytes:
    """Render one bounded page for the desktop reader."""
    with _pdf_lock, pymupdf.open(path) as document:
        if not 1 <= number <= len(document):
            raise IndexError("Page outside the document")
        page = document[number - 1]
        scale = 2400 / max(page.rect.width, page.rect.height, 1)
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png")


def extract_pages(path: Path) -> list[str]:
    """Separate text blocks so the chunker can prefer paragraph breaks."""
    with path.open("rb") as stream:
        if b"%PDF-" not in stream.read(1024):
            raise ValueError("File content does not match PDF extension")
    with _pdf_lock, pymupdf.open(path) as document:
        if not document.is_pdf or document.needs_pass:
            raise ValueError("Expected an unlocked PDF")
        return [
            "\n\n".join(block[4].strip() for block in page.get_text("blocks", sort=True)
                        if block[6] == 0)
            for page in document
        ]
