import asyncio
import os
import httpx
import traceback

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

load_dotenv()

token = os.getenv("MCP_AUTH_TOKEN")

async def probe_server(url):
    if not token:
        raise RuntimeError("MCP_AUTH_TOKEN was not found in .env")
    headers = {"Authorization": f"Bearer {token}"}

    try:
        async with httpx.AsyncClient(headers=headers) as http_client:
            async with streamable_http_client(
                url,
                http_client=http_client
            ) as (read_stream, write_stream):

                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.list_tools()

                    print(f"\n{url}")
                    print("Authentication: SUCCESS")
                    print("Tools discovered:", len(result.tools))

    except Exception as exc:
        print(f"\n{url}")
        traceback.print_exception(exc)


async def main():
    for port in (8002, 8003):
        await probe_server(f"http://127.0.0.1:{port}/mcp")


if __name__ == "__main__":
    asyncio.run(main())
