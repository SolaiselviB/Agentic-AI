# import tiktoken


# def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50):
#     encoding = tiktoken.get_encoding("o200k_base")
#     tokens = encoding.encode(text)

#     chunks = []
#     start = 0

#     while start < len(tokens):
#         end = start + chunk_size

#         chunk_tokens = tokens[start:end]
#         chunk = encoding.decode(chunk_tokens)

#         chunks.append(chunk)

#         if end >= len(tokens):
#             break

#         start = end - overlap

#     return chunks


# c - 5


import re
import tiktoken


encoding = tiktoken.get_encoding("o200k_base")


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50):
    """Keep the existing fixed-size chunking function available."""

    tokens = encoding.encode(text)
    chunks = []
    start = 0

    while start < len(tokens):
        end = start + chunk_size
        chunks.append(encoding.decode(tokens[start:end]))

        if end >= len(tokens):
            break

        start = end - overlap

    return chunks



def chunk_markdown(text: str, chunk_size: int = 500):
    """Split Markdown by headings while keeping tables together."""

    lines = text.splitlines()

    title = "Unknown document"
    effective_date = None
    sections = []

    # Extract document title
    for line in lines:
        match = re.match(r"^\s*#\s+(.+)", line)
        if match:
            title = match.group(1).strip()
            break

    # Extract effective date, including bold Markdown formatting
    date_match = re.search(
        r"Effective date:\*{0,2}\s*(\d{4}-\d{2}-\d{2})",
        text,
        re.IGNORECASE,
    )

    if date_match:
        effective_date = date_match.group(1)

    current_section = title
    current_block = []

    def save_block():
        nonlocal current_block

        content = "\n".join(current_block).strip()

        if content:
            sections.append((current_section, content))

        current_block = []

    # Split content by Markdown headings
    for line in lines:

        heading = re.match(r"^\s*#{1,6}\s+(.+)", line)

        if heading:
            heading_text = heading.group(1).strip()

            if heading_text == title:
                continue

            save_block()
            current_section = heading_text
            continue

        current_block.append(line)

    save_block()

    chunks = []
    current_content = []
    current_tokens = 0
    current_chunk_section = None

    def save_chunk():
        nonlocal current_content, current_tokens, current_chunk_section

        if not current_content:
            return

        header = (
            f"Document: {title}\n"
            f"Section: {current_chunk_section}\n"
            f"Effective date: {effective_date or 'Not specified'}\n\n"
        )

        chunks.append({
            "content": header + "\n\n".join(current_content),
            "metadata": {
                "document_type": "policy",
                "title": title,
                "section": current_chunk_section,
                "effective_date": effective_date,
            },
        })

        current_content = []
        current_tokens = 0
        current_chunk_section = None

    for section, block in sections:

        block_tokens = len(encoding.encode(block))


        if current_content and current_chunk_section != section:
            save_chunk()
        
        
        # Do not split a complete table block.
        is_table = block.lstrip().startswith("|")

        if current_content and current_tokens + block_tokens > chunk_size:
            save_chunk()

        if current_chunk_section is None:
            current_chunk_section = section

        current_content.append(block)
        current_tokens += block_tokens

        if is_table and block_tokens > chunk_size:
            save_chunk()

    save_chunk()

    return chunks
