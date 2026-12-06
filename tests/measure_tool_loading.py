import asyncio

from desk.llm import count_tokens
from desk.mcp_client import (
    discover_all_tools,
    convert_to_openai_tools,
    select_relevant_tools,
)

QUESTION = "Find the stock availability for a product."


async def main():
    all_tools, _ = await discover_all_tools()

    selected = select_relevant_tools(
        QUESTION,
        all_tools,
        max_tools=8,
    )

    all_definitions = convert_to_openai_tools(all_tools)
    selected_definitions = convert_to_openai_tools(selected)

    all_tokens = count_tokens(all_definitions)
    selected_tokens = count_tokens(selected_definitions)

    reduction = (
        (all_tokens - selected_tokens) / all_tokens * 100
        if all_tokens else 0
    )

    print("\n===== TOOL LOADING COMPARISON =====")
    print("Question:", QUESTION)
    print("Available tools:", len(all_tools))
    print("Selected tools:", len(selected))
    print("All tool definition tokens:", all_tokens)
    print("Selected tool definition tokens:", selected_tokens)
    print(f"Token reduction: {reduction:.2f}%")
    print("===================================\n")


if __name__ == "__main__":
    asyncio.run(main())