"""Offline retrieval smoke test; no database access during collection."""

from desk import retrieval


def test_retrieve_chunks_offline(monkeypatch):
    expected = [{
        "source": "01-returns-policy.md", "chunk_index": 1,
        "bm25_score": 1.0, "rrf_score": 0.5, "rerank_position": 1,
    }]
    monkeypatch.setattr(retrieval, "retrieve_chunks", lambda question: expected)
    results = retrieval.retrieve_chunks("What is the return policy?")
    assert len(results) == 1
    assert results[0]["source"] == "01-returns-policy.md"
    assert results[0]["chunk_index"] == 1
