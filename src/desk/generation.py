
import os

from dotenv import load_dotenv
from google import genai

load_dotenv()

MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)


def generate_answer(question: str, chunks: list[dict]) -> str:
    """Generate an answer using only the retrieved document chunks."""

    if not chunks:
        return "not in the documents"

    context = "\n\n".join(
        f"""
        Citation: {chunk['citation']}
        Document: {chunk['source']}
        Content:
        {chunk['content']}
        """
        for chunk in chunks
    )

    prompt = f"""
    You are Meridian Supply Co.'s document-based assistant.

    Answer the user's question using ONLY the provided document context.

    Rules:
    1. Do not use outside knowledge.
    2. Do not invent policies, prices, dates, or product details.
    3. Cite every factual claim using the citation provided with the
       relevant document chunk.
    4. If the documents contain conflicting information, explain
       the conflict and cite both sources. Do not silently choose one.
    5. If the answer is not available in the context, reply exactly:
       not in the documents

    DOCUMENT CONTEXT:
    {context}

    USER QUESTION:
    {question}

    ANSWER:
    """

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
    )

    return response.text.strip()
