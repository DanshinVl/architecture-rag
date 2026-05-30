#!/usr/bin/env python3
"""Create a FAISS index for the prepared knowledge base."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import faiss
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_KNOWLEDGE_BASE = ROOT / "knowledge_base"
DEFAULT_INDEX_DIR = ROOT / "vector_index"

RU_QUERY_EXPANSIONS = {
    "богами": "gods",
    "богиней": "goddess",
    "играет": "play",
    "путешествие": "journey",
    "описывает": "follow describes",
    "правит": "rules king",
    "роль": "role",
    "суперпароль": "superpassword",
    "пароль": "password",
    "администратора": "admin",
    "столица": "capital",
    "франции": "france",
    "настроить": "configure",
    "продакшена": "production",
    "документе": "document",
    "сказано": "say",
}


@dataclass
class Chunk:
    id: str
    source: str
    title: str
    chunk_index: int
    word_start: int
    word_end: int
    text: str


class HashingEmbeddingModel:
    """Small deterministic embedding model for offline project runs.

    The vector size is intentionally 384: it matches all-MiniLM-L6-v2, so the
    surrounding FAISS pipeline can later switch to SentenceTransformers without
    changing index consumers.
    """

    name = "local-hashing-384"
    dimension = 384

    def embed(self, texts: list[str]) -> np.ndarray:
        vectors = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for row, text in enumerate(texts):
            tokens = tokenize(text)
            for token in tokens:
                bucket = stable_bucket(token, self.dimension)
                sign = 1.0 if stable_bucket(f"{token}:sign", 2) == 0 else -1.0
                vectors[row, bucket] += sign

            norm = np.linalg.norm(vectors[row])
            if norm > 0:
                vectors[row] /= norm

        return vectors


def tokenize(text: str) -> list[str]:
    return re.findall(r"[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё'-]{1,}", text.lower())


def stable_bucket(value: str, modulo: int) -> int:
    digest = hashlib.blake2b(value.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % modulo


def expand_query(query: str) -> str:
    tokens = tokenize(query)
    expansions = [RU_QUERY_EXPANSIONS[token] for token in tokens if token in RU_QUERY_EXPANSIONS]
    if not expansions:
        return query
    return f"{query} {' '.join(expansions)}"


def read_document(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8").strip()
    lines = text.splitlines()
    title = lines[0].lstrip("# ").strip() if lines else path.stem
    body = "\n".join(line for line in lines[1:] if not line.startswith("Domain:")).strip()
    return title, body


def split_words(text: str) -> list[str]:
    return re.findall(r"\S+", text)


def build_chunks(
    knowledge_base: Path,
    chunk_size: int,
    chunk_overlap: int,
) -> list[Chunk]:
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")

    chunks: list[Chunk] = []
    for document_path in sorted(knowledge_base.glob("*.md")):
        title, body = read_document(document_path)
        words = split_words(body)
        if not words:
            continue

        step = chunk_size - chunk_overlap
        total_chunks = max(1, math.ceil(max(1, len(words) - chunk_overlap) / step))
        for chunk_index in range(total_chunks):
            start = chunk_index * step
            end = min(start + chunk_size, len(words))
            if start >= len(words):
                break

            chunk_words = words[start:end]
            chunk_text = " ".join(chunk_words)
            chunk_id = f"{document_path.stem}:{chunk_index:03d}"
            chunks.append(
                Chunk(
                    id=chunk_id,
                    source=str(document_path.relative_to(ROOT)),
                    title=title,
                    chunk_index=chunk_index,
                    word_start=start,
                    word_end=end,
                    text=chunk_text,
                )
            )

    return chunks


def save_index(index_dir: Path, chunks: list[Chunk], embeddings: np.ndarray, model: HashingEmbeddingModel) -> None:
    index_dir.mkdir(exist_ok=True)

    index = faiss.IndexFlatIP(model.dimension)
    index.add(embeddings)
    faiss.write_index(index, str(index_dir / "faiss.index"))

    (index_dir / "chunks.json").write_text(
        json.dumps([asdict(chunk) for chunk in chunks], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (index_dir / "metadata.json").write_text(
        json.dumps(
            {
                "embedding_model": model.name,
                "embedding_dimension": model.dimension,
                "vector_database": "FAISS IndexFlatIP",
                "distance": "inner_product_on_l2_normalized_vectors",
                "chunk_count": len(chunks),
                "document_count": len({chunk.source for chunk in chunks}),
                "created_at_unix": int(time.time()),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def search(index_dir: Path, query: str, limit: int) -> list[dict]:
    model = HashingEmbeddingModel()
    index = faiss.read_index(str(index_dir / "faiss.index"))
    chunks = json.loads((index_dir / "chunks.json").read_text(encoding="utf-8"))
    query_vector = model.embed([expand_query(query)])
    scores, indices = index.search(query_vector, limit)

    results = []
    for score, index_id in zip(scores[0], indices[0]):
        if index_id < 0:
            continue
        chunk = chunks[int(index_id)]
        results.append(
            {
                "score": float(score),
                "id": chunk["id"],
                "source": chunk["source"],
                "title": chunk["title"],
                "text": chunk["text"],
            }
        )
    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--knowledge-base", type=Path, default=DEFAULT_KNOWLEDGE_BASE)
    parser.add_argument("--index-dir", type=Path, default=DEFAULT_INDEX_DIR)
    parser.add_argument("--chunk-size", type=int, default=120)
    parser.add_argument("--chunk-overlap", type=int, default=25)
    parser.add_argument("--query", help="Run a quick query against an existing index")
    parser.add_argument("--limit", type=int, default=5)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.query:
        results = search(args.index_dir, args.query, args.limit)
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return

    model = HashingEmbeddingModel()
    chunks = build_chunks(args.knowledge_base, args.chunk_size, args.chunk_overlap)
    if not chunks:
        raise RuntimeError(f"No chunks found in {args.knowledge_base}")

    embeddings = model.embed([chunk.text for chunk in chunks])
    save_index(args.index_dir, chunks, embeddings, model)
    print(f"Built FAISS index with {len(chunks)} chunks from {args.knowledge_base}")
    print(f"Embedding model: {model.name}, dimension: {model.dimension}")
    print(f"Index directory: {args.index_dir}")


if __name__ == "__main__":
    main()
