from desk.retrieval import retrieve_chunks

results = retrieve_chunks("What is the return policy?")

print("Retrieved:", len(results))

for result in results:
    print(
        result["source"],
        "| chunk", result["chunk_index"],
        "| BM25 score", result["bm25_score"],
        "| RRF score", result["rrf_score"],
        "| rerank position", result["rerank_position"]
    )