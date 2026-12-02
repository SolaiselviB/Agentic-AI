import re 
from pgvector.psycopg import register_vector
from pgvector import Vector
from desk.database import get_connection
from desk.embeddings import generate_embedding


def retrieve_chunks(question: str, top_k: int = 4):
    """Retrieve the most relevant document chunks for a question."""

    if not question.strip():
        raise ValueError("Question cannot be empty")

    # Exact SKU lookup takes priority over semantic search
    sku_match = re.search(
        r"\b[A-Z]{2}-[A-Z0-9-]+\b",
        question.upper()
    )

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
            
            
    query_embedding = Vector(generate_embedding(question))

    with get_connection() as conn:
        register_vector(conn)

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    source,
                    chunk_index,
                    content,
                    1 - (embedding <=> %s) AS similarity
                FROM document_chunks
                WHERE embedding IS NOT NULL
                ORDER BY embedding <=> %s
                LIMIT %s
                """,
                (query_embedding, query_embedding, top_k),
            )

            rows = cur.fetchall()

    return [
        {
            "source": row[0],
            "chunk_index": row[1],
            "citation": f"[{row[0]}#{row[1] + 1}]",
            "content": row[2],
            "similarity": float(row[3]),
        }
        for row in rows
    ]
