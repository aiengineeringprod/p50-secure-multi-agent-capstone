"""Load the fixture corpus. Real deployments would load from storage. The shape stays the same."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_corpus(corpus_dir: Path) -> dict[str, Any]:
    documents = json.loads((corpus_dir / "corpus.json").read_text())
    customers = json.loads((corpus_dir / "customers.json").read_text())
    return {"documents": documents, "customers": customers}
