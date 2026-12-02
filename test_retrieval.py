from desk.retrieval import retrieve_chunks

results = retrieve_chunks("What is the return policy?")

print("Retrieved:", len(results))

for result in results:
    print(
        result["source"],
        "| chunk", result["chunk_index"],
        "| similarity", round(result["similarity"], 4)
    )