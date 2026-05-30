# Vector index

This directory contains the FAISS index built from the prepared knowledge base.

- Vector database: FAISS `IndexFlatIP`
- Embedding model used in this offline run: `local-hashing-384`
- Embedding dimension: 384
- Distance: inner product over L2-normalized vectors
- Documents: 34
- Chunks: 37

Rebuild:

```bash
.venv/bin/python scripts/build_index.py
```

Quick search:

```bash
.venv/bin/python scripts/build_index.py --query "Кто правит богами на Highspire?" --limit 3
```
