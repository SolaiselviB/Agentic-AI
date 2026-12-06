import re
import os
import json
from mcp import ClientSession
from mcp.client.streamable_http import (
    streamable_http_client,
    httpx2,
)
from dotenv import load_dotenv
from pathlib import Path
from mcp.client.stdio import stdio_client, StdioServerParameters

TOOL_SERVER_MAP = {}

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

# MCP_SERVER_URL = os.getenv("MCP_SERVER_URL")

# if not MCP_SERVER_URL:
#     raise RuntimeError("MCP_SERVER_URL environment variable is missing.")


def get_server_config(server_name="meridian-ops"):
    raw_config = os.getenv("MCP_SERVERS")

    if not raw_config:
        raise RuntimeError("MCP_SERVERS environment variable is missing.")

    try:
        servers = json.loads(raw_config)
    except json.JSONDecodeError as exc:
        raise RuntimeError("MCP_SERVERS contains invalid JSON.") from exc

    for server in servers:
        if server.get("name") == server_name:
            url = server.get("url")
            token_env = server.get("token_env")
            token = os.getenv(token_env) if token_env else None

            if not url:
                raise RuntimeError(f"URL missing for MCP server: {server_name}")

            if not token:
                raise RuntimeError(f"Authentication token missing for MCP server: {server_name}")

            return url, token

    raise RuntimeError(f"MCP server not configured: {server_name}")



def get_all_server_configs():
    raw_config = os.getenv("MCP_SERVERS")

    if not raw_config:
        raise RuntimeError("MCP_SERVERS environment variable is missing.")

    try:
        servers = json.loads(raw_config)
    except json.JSONDecodeError as exc:
        raise RuntimeError("MCP_SERVERS contains invalid JSON.") from exc

    if not isinstance(servers, list) or not servers:
        raise RuntimeError("MCP_SERVERS must contain a non-empty list.")

    configs = []

    for server in servers:
        name = server.get("name")
        transport = server.get("transport", "streamable-http")

        if not name:
            raise RuntimeError("Every MCP server must have a name.")

        if transport == "streamable-http":
            url = server.get("url")
            token_env = server.get("token_env")
            token = os.getenv(token_env) if token_env else None

            if not url or not token:
                raise RuntimeError(
                    f"URL or authentication token missing for server: {name}"
                )

            configs.append({
                "name": name,
                "transport": transport,
                "url": url,
                "token": token,
            })

        elif transport == "stdio":
            command = server.get("command")
            args = server.get("args", [])

            if not command:
                raise RuntimeError(
                    f"Command missing for STDIO server: {name}"
                )

            configs.append({
                "name": name,
                "transport": transport,
                "command": command,
                "args": args,
            })

        else:
            raise RuntimeError(
                f"Unsupported transport '{transport}' for server: {name}"
            )

    return configs

async def connect_to_server(server_name="meridian-ops"):
    configs = get_all_server_configs()

    config = next(
        (item for item in configs if item["name"] == server_name),
        None,
    )

    if config is None:
        raise RuntimeError(f"MCP server not configured: {server_name}")

    if config["transport"] == "stdio":
        server_params = StdioServerParameters(
            command=config["command"],
            args=config["args"],
        )

        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                print(f"Connected to {server_name} MCP server!")
                return await session.list_tools()

    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {config['token']}"}
    ) as http_client:
        async with streamable_http_client(
            config["url"],
            http_client=http_client,
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                print(f"Connected to {server_name} MCP server!")
                return await session.list_tools()
            
            
async def discover_all_tools():
    server_configs = get_all_server_configs()

    all_tools = []
    tool_server_map = {}

    for config in server_configs:
        server_name = config["name"]

        print(f"\nDiscovering tools from: {server_name}")

        result = await connect_to_server(server_name)

        for tool in result.tools:
            if tool.name in tool_server_map:
                raise RuntimeError(
                    f"Duplicate MCP tool name found: {tool.name}"
                )

            all_tools.append(tool)
            tool_server_map[tool.name] = server_name

    print(f"\nTotal MCP tools discovered: {len(all_tools)}")

    TOOL_SERVER_MAP.clear()
    TOOL_SERVER_MAP.update(tool_server_map)

    return all_tools, tool_server_map

def convert_to_openai_tools(mcp_tools):
    openai_tools = []

    for tool in mcp_tools:
        openai_tools.append({
            "type": "function",
            "name": tool.name,
            "description": tool.description or "",
            "parameters": tool.input_schema,
        })

    return openai_tools

def select_relevant_tools(question, mcp_tools, max_tools=8):
    """Select relevant tools using local keyword matching."""

    words = set(re.findall(r"[a-zA-Z_]+", question.lower()))

    scored_tools = []

    for tool in mcp_tools:
        description = f"{tool.name} {tool.description or ''}".lower()
        tool_words = set(re.findall(r"[a-zA-Z_]+", description))

        score = len(words & tool_words)

        if score > 0:
            scored_tools.append((score, tool))

    scored_tools.sort(key=lambda item: item[0], reverse=True)

    selected = [tool for score, tool in scored_tools[:max_tools]]

    return selected

async def call_mcp_tool(tool_name, arguments, server_name=None):
    if server_name is None:
        server_name = TOOL_SERVER_MAP.get(tool_name)

    if server_name is None:
        raise RuntimeError(
            f"No MCP server found for tool: {tool_name}. "
            "Run discover_all_tools() first."
        )

    configs = get_all_server_configs()

    config = next(
        (item for item in configs if item["name"] == server_name),
        None,
    )

    if config is None:
        raise RuntimeError(f"MCP server not configured: {server_name}")

    if config["transport"] == "stdio":
        server_params = StdioServerParameters(
            command=config["command"],
            args=config["args"],
        )

        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                result = await session.call_tool(
                    tool_name,
                    arguments=arguments,
                )

    else:
        async with httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {config['token']}"}
        ) as http_client:
            async with streamable_http_client(
                config["url"],
                http_client=http_client,
            ) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()

                    result = await session.call_tool(
                        tool_name,
                        arguments=arguments,
                    )

    if result.is_error:
        return {
            "ok": False,
            "error": [
                item.text
                for item in result.content
                if hasattr(item, "text")
            ],
        }

    for item in result.content:
        if hasattr(item, "text"):
            try:
                return json.loads(item.text)
            except json.JSONDecodeError:
                return {"ok": True, "result": item.text}

    return {"ok": True, "result": None}