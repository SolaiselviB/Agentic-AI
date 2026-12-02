
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()


def get_connection():
    return psycopg.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=os.getenv("PG_PORT", "5548"),
        dbname=os.getenv("PG_DATABASE", "embeddings_db"),
        user=os.getenv("PG_USER", "learner"),
        password=os.getenv("PG_PASSWORD"),
    )
