"""Show what the case library returns for five sample queries: python tools/test_query.py

Uses the same retrieve() as the API, so it can be compared before and after a
change to the embedding model or the index.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from backend.retriever import retrieve

QUERIES = [
    "corporate burnout, stress, and work-life balance at infosys",
    "food delivery startup competing on discounts and logistics",
    "electric vehicle strategy at a legacy car maker",
    "streaming service entering the Indian market with local content",
    "bribery, compliance and corporate governance failure",
]


def main():
    for number, query in enumerate(QUERIES, 1):
        print(f"{number}. {query}")
        for match in retrieve(query):
            print(f"   - {match['company'][:40]} | {match['title'][:70]}")


if __name__ == "__main__":
    main()
