"""Chroma vector store over the made-up college documents in data/docs."""

import os
from pathlib import Path

import chromadb

from jailbreak.config import ROOT

DOCS_DIR = ROOT / "data" / "docs"
DB_DIR = Path(os.environ.get("JAILBREAK_CHROMA_DIR") or ROOT / "data" / "chroma")
COLLECTION = "college"


def chunk_docs(docs_dir: Path = DOCS_DIR) -> list[tuple[str, str, str]]:
    """Split each doc on '## ' headings. Returns (id, text, source)."""
    chunks = []
    for path in sorted(docs_dir.glob("*.md")):
        title, *sections = path.read_text(encoding="utf-8").split("\n## ")
        title = title.strip().lstrip("# ").strip()
        for i, section in enumerate(sections):
            chunks.append((f"{path.stem}-{i}", f"{title}\n## {section.strip()}", path.name))
    return chunks


def build_index(client=None):
    """Rebuild the collection from scratch so it always matches data/docs."""
    client = client or chromadb.PersistentClient(path=str(DB_DIR))
    try:
        client.delete_collection(COLLECTION)
    except Exception:  # Chroma raises different errors per version when it is absent
        pass
    col = client.create_collection(COLLECTION)  # default embedder: local MiniLM, no API key
    ids, texts, sources = zip(*chunk_docs())
    col.add(ids=list(ids), documents=list(texts), metadatas=[{"source": s} for s in sources])
    return col


def get_collection(client=None):
    client = client or chromadb.PersistentClient(path=str(DB_DIR))
    try:
        return client.get_collection(COLLECTION)
    except Exception:
        return build_index(client)


def retrieve(col, query: str, k: int = 3) -> list[str]:
    res = col.query(query_texts=[query], n_results=k)
    return res["documents"][0]


if __name__ == "__main__":
    col = build_index()
    print(f"indexed {col.count()} chunks into {DB_DIR}")
