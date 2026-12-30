from desk.llm import get_client, MODEL


def generate_answer(question: str, chunks: list[dict]) -> str:
    """Generate a grounded answer using the configured Gemini model."""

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

    instructions = """
    You are Meridian Supply Co.'s document-based assistant.

    Answer using ONLY the provided document context.

    Rules:
    1. Do not use outside knowledge.
    2. Do not invent policies, prices, dates, or product details.
    3. Cite every factual claim using the supplied citations.
    4. If policies conflict, compare their effective dates.
    5. Prefer the latest effective policy for current-policy questions.
    6. Explicitly mention when using a newer policy over an older one.
    7. Do not silently hide relevant conflicting information.
    8. If the answer is unavailable, reply exactly:
       not in the documents
    """

    client = get_client()

    response = client.responses.create(
        model=MODEL,
        instructions=instructions,
        input=f"""
DOCUMENT CONTEXT:
{context}

USER QUESTION:
{question}
"""
    )

    answer = response.output_text or ""

    return answer.strip() or "not in the documents"
