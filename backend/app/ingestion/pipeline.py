"""Ingestion: load -> chunk -> embed -> store. Idempotent: a document whose content hash is unchanged is skipped."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from ..providers.base import ModelProvider
from ..store import Store
from .chunker import chunk_text
from .loader import load_corpus


async def ingest_corpus(corpus_dir: Path, store: Store, provider: ModelProvider) -> dict[str, int]:
    corpus = load_corpus(corpus_dir)
    counts = {"documents_ingested": 0, "documents_skipped": 0, "chunks_written": 0, "customers": 0}
    for doc in corpus["documents"]:
        sha = hashlib.sha256(f"{doc['title']}\n{doc['text']}".encode()).hexdigest()
        if await store.document_sha(doc["tenant_id"], doc["doc_key"]) == sha:
            counts["documents_skipped"] += 1
            continue
        pieces = chunk_text(doc["text"])
        embeddings = await provider.embed(pieces)
        await store.replace_document(
            tenant_id=doc["tenant_id"],
            doc_key=doc["doc_key"],
            title=doc["title"],
            classification=doc["classification"],
            sha=sha,
            chunks=list(zip(pieces, embeddings, strict=True)),
        )
        counts["documents_ingested"] += 1
        counts["chunks_written"] += len(pieces)
    for row in corpus["customers"]:
        await store.upsert_customer(row["tenant_id"], row)
        counts["customers"] += 1
    return counts


def describe(counts: dict[str, Any]) -> str:
    return ", ".join(f"{key}={value}" for key, value in counts.items())
