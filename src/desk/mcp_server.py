import argparse
import time

from pydantic import AnyHttpUrl

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from pathlib import Path

from mcp.server import MCPServer
from desk import tools as business_tools


RESOURCE_URL = "http://127.0.0.1:8000/mcp"

KNOWN_TOKENS = {
    "meridian-read-token": AccessToken(
        token="meridian-read-token",
        client_id="meridian-reader",
        scopes=["read"],
        resource=RESOURCE_URL,
    ),
    "meridian-write-token": AccessToken(
        token="meridian-write-token",
        client_id="meridian-writer",
        scopes=["read", "write"],
        resource=RESOURCE_URL,
    ),
}


class StaticTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        return KNOWN_TOKENS.get(token)

# --------------------------------------------------
# 1. Create the MCP server
# --------------------------------------------------

server = MCPServer(
    name="meridian-ops",
    version="1.0.0",
    instructions=(
        "Meridian Operations server. "
        "Provides order, catalogue, stock and policy operations."
    ),
    token_verifier=StaticTokenVerifier(),
    auth=AuthSettings(
        issuer_url=AnyHttpUrl("https://meridian.local"),
        resource_server_url=AnyHttpUrl(RESOURCE_URL),
        required_scopes=["read"],
        validate_token_resource=True,
    ),
)


# --------------------------------------------------
# 2. Register business tools
# --------------------------------------------------

@server.tool(description="Retrieve details for a specific order.")
def get_order(order_id: str) -> dict:
    return business_tools.get_order(order_id)


@server.tool(description="Find orders belonging to a customer.")
def search_orders(customer_name: str) -> dict:
    return business_tools.search_orders(customer_name)


@server.tool(description="Search the product catalogue.")
def search_catalog(query: str, filters: dict) -> dict:
    return business_tools.search_catalog(query, filters)


@server.tool(description="Check stock availability for one SKU.")
def check_stock(sku: str) -> dict:
    return business_tools.check_stock(sku)


@server.tool(description="Check stock availability for multiple SKUs.")
def check_stock_bulk(skus: list[str]) -> dict:
    return business_tools.check_stock_bulk(skus)


@server.tool(description="Search company policies.")
def search_policies(query: str) -> dict:
    return business_tools.search_policies(query)


@server.tool(description="Create an email draft. This does not send the email.")
def draft_email(to: str, subject: str, body: str) -> dict:
    access_token = get_access_token()

    if access_token is None:
        raise PermissionError("Authentication required.")

    if "write" not in access_token.scopes:
        raise PermissionError("Write permission required.")

    return business_tools.draft_email(to, subject, body)

# --------------------------------------------------
# 3. Expose policy documents as MCP resources
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]
POLICY_DIR = PROJECT_ROOT / "seed_data" / "policies"


@server.resource(
    "policy://{filename}",
    name="policy-document",
    description="Read a Meridian Supply Co. policy document by filename.",
    mime_type="text/markdown",
)
def read_policy(filename: str) -> str:
    # Only allow Markdown files from the policy directory.
    allowed_files = {
        path.name for path in POLICY_DIR.glob("*.md")
    }

    if filename not in allowed_files:
        raise ValueError("Policy document not found.")

    return (POLICY_DIR / filename).read_text(encoding="utf-8")


# --------------------------------------------------
# 4. Register a reusable prompt
# --------------------------------------------------

@server.prompt(
    name="delay-apology",
    description="Draft a polite customer apology for an order delay.",
)
def delay_apology(customer_name: str, order_id: str) -> list[dict]:
    return [
        {
            "role": "user",
            "content": (
                f"Write a polite and professional apology email to "
                f"{customer_name} about the delay in order {order_id}. "
                "Acknowledge the inconvenience, avoid inventing delivery "
                "dates, and use only verified order information."
            ),
        }
    ]


# --------------------------------------------------
# 5. Start the server using stdio
# --------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
    )
    args = parser.parse_args()

    if args.transport == "stdio":
        server.run(transport="stdio")
    else:
        import asyncio

        asyncio.run(
            server.run_streamable_http_async(
                host="127.0.0.1",
                port=8000,
                streamable_http_path="/mcp",
                stateless_http=True,
            )
        )
