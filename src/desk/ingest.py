import csv
import time
from pathlib import Path

from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

from desk.chunking import chunk_markdown
from desk.embeddings import generate_embeddings
from desk.database import get_connection


POLICY_DIR = Path("seed_data/policies")



def ingest_policies():
    files = sorted(POLICY_DIR.glob("*.md"))

    inserted = 0
    skipped = 0
    updated = 0
    deleted = 0

    with get_connection() as conn:
        register_vector(conn)

        for file_path in files:
            source = file_path.name
            content = file_path.read_text(encoding="utf-8")

            chunks = chunk_markdown(content)

            print(f"\nProcessing: {source}")
            print(f"Structure-aware chunks: {len(chunks)}")

            # Read existing chunks for this document.
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT chunk_index, content, metadata
                    FROM document_chunks
                    WHERE source = %s
                    """,
                    (source,),
                )

                existing_rows = cur.fetchall()

            existing = {
                row[0]: {
                    "content": row[1],
                    "metadata": row[2],
                }
                for row in existing_rows
            }

            pending = []

            # Identify new or changed chunks.
            for index, chunk in enumerate(chunks):
                chunk_content = chunk["content"]

                metadata = {
                    **chunk["metadata"],
                    "model": "gemini-embedding-2",
                }

                old = existing.get(index)

                if (
                    old
                    and old["content"] == chunk_content
                    and old["metadata"] == metadata
                ):
                    skipped += 1
                    continue

                pending.append((index, chunk_content, metadata, old is not None))

            # Generate all required embeddings in one batch.
            if pending:
                vectors = generate_embeddings(
                    [item[1] for item in pending]
                )
            else:
                vectors = []

            # Update the database only after embedding generation succeeds.
            with conn.cursor() as cur:

                # Remove obsolete chunks from the old chunking structure.
                cur.execute(
                    """
                    DELETE FROM document_chunks
                    WHERE source = %s AND chunk_index >= %s
                    """,
                    (source, len(chunks)),
                )

                deleted += cur.rowcount

                for item, embedding in zip(pending, vectors):
                    index, chunk_content, metadata, was_existing = item

                    cur.execute(
                        """
                        INSERT INTO document_chunks
                            (source, chunk_index, content, embedding, metadata)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (source, chunk_index)
                        DO UPDATE SET
                            content = EXCLUDED.content,
                            embedding = EXCLUDED.embedding,
                            metadata = EXCLUDED.metadata
                        """,
                        (
                            source,
                            index,
                            chunk_content,
                            embedding,
                            Jsonb(metadata),
                        ),
                    )

                    if was_existing:
                        updated += 1
                    else:
                        inserted += 1

            conn.commit()

    print("\n===== POLICY INGESTION SUMMARY =====")
    print("New chunks inserted:", inserted)
    print("Changed chunks updated:", updated)
    print("Unchanged chunks skipped:", skipped)
    print("Obsolete chunks deleted:", deleted)


def ingest_catalog():
    batch_size = 20

    inserted = 0
    skipped = 0
    updated = 0

    with CATALOG_FILE.open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        products = list(reader)

    with get_connection() as conn:
        register_vector(conn)

        for start in range(0, len(products), batch_size):
            batch = products[start:start + batch_size]

            pending = []

            with conn.cursor() as cur:
                for index, product in enumerate(batch, start=start):
                    sku = product["sku"].strip()

                    content = (
                        f"SKU: {sku}\n"
                        f"Product: {product['name']}\n"
                        f"Category: {product['category']}\n"
                        f"Unit Price: ${product['unit_price']}\n"
                        f"Stock: {product['stock']} units\n"
                        f"Specifications: {product['specs']}"
                    )

                    cur.execute(
                        """
                        SELECT content
                        FROM document_chunks
                        WHERE source = %s AND chunk_index = %s
                        """,
                        ("catalog.csv", index),
                    )

                    existing = cur.fetchone()

                    if existing and existing[0] == content:
                        skipped += 1
                        continue

                    pending.append((index, sku, content, existing is not None))

            if not pending:
                print(f"Batch {start // batch_size + 1}: No new embeddings needed")
                continue

            vectors = generate_embeddings(
                [item[2] for item in pending]
            )
            time.sleep(2)

            with conn.cursor() as cur:
                for item, embedding in zip(pending, vectors):
                    index, sku, content, was_existing = item

                    metadata = {
                        "document_type": "catalog",
                        "sku": sku,
                        "model": "gemini-embedding-2",
                    }

                    cur.execute(
                        """
                        INSERT INTO document_chunks
                            (source, chunk_index, content, embedding, metadata)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (source, chunk_index)
                        DO UPDATE SET
                            content = EXCLUDED.content,
                            embedding = EXCLUDED.embedding,
                            metadata = EXCLUDED.metadata
                        """,
                        (
                            "catalog.csv",
                            index,
                            content,
                            embedding,
                            Jsonb(metadata),
                        ),
                    )

                    if was_existing:
                        updated += 1
                    else:
                        inserted += 1

            conn.commit()

            print(
                f"Batch {start // batch_size + 1}: "
                f"{len(pending)} embeddings processed"
            )

    print("\n===== CATALOG INGESTION SUMMARY =====")
    print("New products inserted:", inserted)
    print("Existing products skipped:", skipped)
    print("Changed products updated:", updated)



if __name__ == "__main__":
    ingest_policies()
    ingest_catalog()
