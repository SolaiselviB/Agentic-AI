import tiktoken


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50):
    encoding = tiktoken.get_encoding("o200k_base")
    tokens = encoding.encode(text)

    chunks = []
    start = 0

    while start < len(tokens):
        end = start + chunk_size

        chunk_tokens = tokens[start:end]
        chunk = encoding.decode(chunk_tokens)

        chunks.append(chunk)

        if end >= len(tokens):
            break

        start = end - overlap

    return chunks