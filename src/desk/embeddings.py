
import os
from google.genai import types
from dotenv import load_dotenv
from google import genai
from google.genai import types
load_dotenv()

MODEL_NAME = os.getenv(
    "GEMINI_EMBEDDING_MODEL",
    "gemini-embedding-2"
)

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)




def generate_embedding(text: str) -> list[float]:
    """Convert text into a Gemini embedding vector."""

    if not text or not text.strip():
        raise ValueError("Text cannot be empty")

    result = client.models.embed_content(
        model=MODEL_NAME,
        contents=text
    )

    return result.embeddings[0].values



def generate_embeddings(texts: list[str]) -> list[list[float]]:
    """Generate separate embeddings for multiple texts in one API request."""

    if not texts:
        return []

    if any(not text.strip() for text in texts):
        raise ValueError("Texts cannot be empty")

    contents = [
        types.Content(
            parts=[types.Part.from_text(text=text)]
        )
        for text in texts
    ]

    result = client.models.embed_content(
        model=MODEL_NAME,
        contents=contents,
    )

    embeddings = [item.values for item in result.embeddings]

    if len(embeddings) != len(texts):
        raise ValueError(
            f"Expected {len(texts)} embeddings, received {len(embeddings)}"
        )

    return embeddings



def generate_embeddings(texts: list[str]) -> list[list[float]]:
    """Generate embeddings for multiple texts in one API request."""

    if not texts:
        return []

    if any(not text.strip() for text in texts):
        raise ValueError("Texts cannot be empty")

    contents = [
        types.Content(
            parts=[types.Part.from_text(text=text)]
        )
        for text in texts
    ]

    result = client.models.embed_content(
        model=MODEL_NAME,
        contents=contents,
    )

    embeddings = [item.values for item in result.embeddings]

    if len(embeddings) != len(texts):
        raise ValueError("Embedding count does not match input count")

    return embeddings

