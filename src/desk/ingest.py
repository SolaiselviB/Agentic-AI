import csv
import time
from pathlib import Path

from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

from desk.chunking import chunk_text
from desk.embeddings import generate_embedding, generate_embeddings
from desk.database import get_connection


POLICY_DIR = Path("seed_data/policies")


def ingest_policies():
    files = sorted(POLICY_DIR.glob("*.md"))

    inserted = 0
    skipped = 0
    updated = 0

    with get_connection() as conn:
        register_vector(conn)

        with conn.cursor() as cur:
            for file_path in files:
                content = file_path.read_text(encoding="utf-8")
                chunks = chunk_text(content)

                print(f"\nProcessing: {file_path.name}")

                for index, chunk in enumerate(chunks):
                    source = file_path.name

                    # Check whether this chunk already exists
                    cur.execute(
                        """
                        SELECT content
                        FROM document_chunks
                        WHERE source = %s AND chunk_index = %s
                        """,
                        (source, index),
                    )

                    existing = cur.fetchone()

                    if existing and existing[0] == chunk:
                        skipped += 1
                        continue

                    # Generate embedding only for new or changed content
                    embedding = generate_embedding(chunk)

                    metadata = {
                        "document_type": "policy",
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
                            source,
                            index,
                            chunk,
                            embedding,
                            Jsonb(metadata),
                        ),
                    )

                    if existing:
                        updated += 1
                    else:
                        inserted += 1

                print(f"Chunks found: {len(chunks)}")

    print("\n===== INGESTION SUMMARY =====")
    print("New chunks inserted:", inserted)
    print("Existing chunks skipped:", skipped)
    print("Changed chunks updated:", updated)





CATALOG_FILE = Path("seed_data/catalog.csv")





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
