"""Extract PDF text locally, retaining empty pages for correct citations."""

from pathlib import Path

import pymupdf


def extract_pages(path: Path) -> list[str]:
    """Separate text blocks so the chunker can prefer paragraph breaks."""
    with path.open("rb") as stream:
        if b"%PDF-" not in stream.read(1024):
            raise ValueError("File content does not match PDF extension")
    with pymupdf.open(path) as document:
        if not document.is_pdf or document.needs_pass:
            raise ValueError("Expected an unlocked PDF")
        return [
            "\n\n".join(block[4].strip() for block in page.get_text("blocks", sort=True)
                        if block[6] == 0)
            for page in document
        ]
