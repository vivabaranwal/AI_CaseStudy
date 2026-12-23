"""Build data/embeddings from data/training_data.json: python tools/build_index.py

Uses the API's own embedder, so stored and query vectors come from one model.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

import chromadb
from chromadb.config import Settings

from backend import config
from backend.embedder import Embedder


def main():
    with open(os.path.join(ROOT, "data", "training_data.json"), encoding="utf-8") as f:
        cases = json.load(f)

    # Build next to the old index and swap at the end: a failed run changes
    # nothing, and no segments of earlier builds are left behind.
    target = os.path.abspath(config.CHROMA_PATH)
    build = tempfile.mkdtemp(prefix="caseiq-index-")
    client = chromadb.PersistentClient(path=build, settings=Settings(anonymized_telemetry=False))
    collection = client.create_collection(config.CHROMA_COLLECTION)

    embedder = Embedder()
    print(f"Embedding {len(cases)} cases...")
    for number, case in enumerate(cases):
        background = case.get("context", {}).get("company_background", "")
        challenge = case.get("narrative_arc", {}).get("core_challenge", "")
        text = f"{background} {challenge}"
        collection.add(
            ids=[str(number)],
            embeddings=[embedder.embed(text)],
            metadatas=[{
                "company": case.get("protagonist", {}).get("organization", "Unknown"),
                "title": case.get("title", "Unknown Case"),
            }],
            documents=[text],
        )

    # Fold the write-ahead log into the one file that is committed.
    database = sqlite3.connect(os.path.join(build, "chroma.sqlite3"))
    database.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    database.close()

    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(build, target)
    shutil.rmtree(build, ignore_errors=True)
    os.chmod(target, 0o755)  # mkdtemp folders are private
    print(f"Done: {target}")


if __name__ == "__main__":
    main()
