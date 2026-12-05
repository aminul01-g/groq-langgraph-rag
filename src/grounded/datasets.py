"""Dataset loading with checksums.

Only public, peer-reviewed retrieval benchmarks and the repo's own committed
documents are used. A dataset is identified by the SHA-256 of every file that
can change a metric, and the checksum is written into every result file, so a
reported number can be traced to exact bytes.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

SCIFACT_URL = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip"


@dataclass(frozen=True)
class BeirDataset:
    corpus: dict[str, dict[str, str]]
    queries: dict[str, str]
    qrels: dict[str, dict[str, float]]
    checksums: dict[str, str]

    def relevant_for(self, query_id: str) -> dict[str, float]:
        return self.qrels.get(query_id, {})


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download_scifact(destination: Path) -> Path:
    """Download and extract BEIR SciFact into ``destination`` (idempotent)."""

    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "scifact"
    if (target / "corpus.jsonl").exists():
        return target
    archive = destination / "scifact.zip"
    if not archive.exists():
        urllib.request.urlretrieve(SCIFACT_URL, archive)
    with zipfile.ZipFile(archive) as bundle:
        root = destination.resolve()
        for member in bundle.namelist():
            resolved = (destination / member).resolve()
            if not str(resolved).startswith(str(root)):
                raise ValueError(f"unsafe path in archive: {member}")
        bundle.extractall(destination)
    if not target.exists():
        raise FileNotFoundError(f"expected {target} after extraction")
    return target


def load_beir_scifact(root: Path) -> BeirDataset:
    """Load the BEIR SciFact layout: ``corpus.jsonl``, ``queries.jsonl``, ``qrels/test.tsv``."""

    corpus: dict[str, dict[str, str]] = {}
    with (root / "corpus.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            corpus[str(row["_id"])] = {
                "title": row.get("title", ""),
                "text": row.get("text", ""),
            }

    queries: dict[str, str] = {}
    with (root / "queries.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            queries[str(row["_id"])] = row["text"]

    qrels: dict[str, dict[str, float]] = {}
    qrels_path = root / "qrels" / "test.tsv"
    with qrels_path.open(encoding="utf-8") as handle:
        header = handle.readline().split()
        if header[:1] == ["query-id"]:
            pass
        else:
            handle.seek(0)
        for line in handle:
            parts = line.split()
            if len(parts) < 3:
                continue
            query_id, corpus_id, score = parts[0], parts[1], float(parts[2])
            qrels.setdefault(query_id, {})[corpus_id] = score

    checksums = {
        "corpus.jsonl": sha256_file(root / "corpus.jsonl"),
        "queries.jsonl": sha256_file(root / "queries.jsonl"),
        "qrels/test.tsv": sha256_file(qrels_path),
    }
    return BeirDataset(corpus=corpus, queries=queries, qrels=qrels, checksums=checksums)
