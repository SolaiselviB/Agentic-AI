import re 
from pgvector.psycopg import register_vector
from pgvector import Vector
from desk.database import get_connection
from desk.embeddings import generate_embedding
from rank_bm25 import BM25Okapi
from desk.llm import rerank_chunks

def tokenize(text: str) -> list[str]:
    """Convert text into lowercase words for BM25 search."""
    return re.findall(r"\b[a-zA-Z0-9-]+\b", text.lower())



def bm25_search(question: str, top_k: int = 20):
    """Retrieve document chunks using BM25 keyword ranking."""

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT source, chunk_index, content, metadata
                FROM document_chunks
                WHERE content IS NOT NULL
            """)
            rows = cur.fetchall()

    if not rows:
        return []

    tokenized_chunks = [tokenize(row[2]) for row in rows]
    bm25 = BM25Okapi(tokenized_chunks)

    question_tokens = tokenize(question)
    scores = bm25.get_scores(question_tokens)

    ranked_indices = sorted(
        range(len(scores)),
        key=lambda i: scores[i],
        reverse=True,
    )

    return [
        {
            "source": rows[i][0],
            "chunk_index": rows[i][1],
            "content": rows[i][2],
            "metadata": rows[i][3],
            "bm25_score": float(scores[i]),
        }
        for i in ranked_indices[:top_k]
        if scores[i] > 0
    ]
    

def reciprocal_rank_fusion(*ranked_lists, k: int = 60):
    """Combine multiple ranked lists using RRF."""

    scores = {}
    chunks = {}

    for ranked_list in ranked_lists:
        for rank, item in enumerate(ranked_list, start=1):
            key = (item["source"], item["chunk_index"])

            scores[key] = scores.get(key, 0) + 1 / (k + rank)
            chunks[key] = item

    ranked_keys = sorted(
        scores,
        key=scores.get,
        reverse=True,
    )

    results = []

    for key in ranked_keys:
        item = chunks[key].copy()
        item["rrf_score"] = scores[key]
        item["citation"] = f"[{item['source']}#{item['chunk_index'] + 1}]"
        results.append(item)

    return results


    
def retrieve_chunks(
    question: str,
    top_k: int = 4,
    query_embedding: list[float] | None = None,
    use_bm25: bool = True,
    use_reranking: bool = True,
):
    """Retrieve chunks using exact SKU, dense search, BM25, and RRF."""

    if not question.strip():
        raise ValueError("Question cannot be empty")

    # 1. Exact SKU lookup takes priority
    sku_match = re.search(r"\b[A-Z]{2}-[A-Z0-9-]+\b", question.upper())

    if sku_match:
        sku = sku_match.group(0)

        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT source, chunk_index, content
                    FROM document_chunks
                    WHERE metadata->>'sku' = %s
                    """,
                    (sku,),
                )
                row = cur.fetchone()

        if row:
            return [{
                "source": row[0],
                "chunk_index": row[1],
                "citation": f"[{row[0]}#{row[1] + 1}]",
                "content": row[2],
                "similarity": 1.0,
            }]

    # 2. Generate or reuse question embedding
    if query_embedding is None:
        query_embedding = generate_embedding(question)

    query_embedding = Vector(query_embedding)

    # 3. Dense vector search: retrieve top 20
    with get_connection() as conn:
        register_vector(conn)

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT source, chunk_index, content, metadata,
                       1 - (embedding <=> %s) AS similarity
                FROM document_chunks
                WHERE embedding IS NOT NULL
                ORDER BY embedding <=> %s
                LIMIT 20
                """,
                (query_embedding, query_embedding),
            )
            rows = cur.fetchall()

    dense_results = [
        {
            "source": row[0],
            "chunk_index": row[1],
            "content": row[2],
            "metadata": row[3],
            "similarity": float(row[4]),
        }
        for row in rows
    ]

   # 4. Choose dense-only or hybrid retrieval
    if use_bm25:
        keyword_results = bm25_search(question, top_k=20)

        combined_results = reciprocal_rank_fusion(
            dense_results,
            keyword_results,
        )
    else:
        combined_results = dense_results

    # 6. Return final top-k chunks
    # return combined_results[:top_k]
    
    # 6. GPT reranking: select the most relevant chunks
   # 6. Apply GPT reranking only when enabled
    if use_reranking:
        return rerank_chunks(
            question,
            combined_results[:20],
            top_k=top_k,
        )

    return combined_results[:top_k]