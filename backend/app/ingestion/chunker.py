"""Paragraph chunking with a size cap. Deterministic, so re-ingestion produces identical chunks."""

from __future__ import annotations

MAX_CHARS = 400


def chunk_text(text: str) -> list[str]:
    chunks: list[str] = []
    for paragraph in (p.strip() for p in text.split("\n\n")):
        if not paragraph:
            continue
        if len(paragraph) <= MAX_CHARS:
            chunks.append(paragraph)
            continue
        current = ""
        for sentence in paragraph.split(". "):
            piece = sentence if sentence.endswith(".") else sentence + "."
            if current and len(current) + len(piece) + 1 > MAX_CHARS:
                chunks.append(current.strip())
                current = piece
            else:
                current = f"{current} {piece}".strip()
        if current:
            chunks.append(current.strip())
    return chunks
