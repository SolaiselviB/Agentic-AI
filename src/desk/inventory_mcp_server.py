import asyncio

from pydantic import AnyHttpUrl

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings

RESOURCE_URL = "http://127.0.0.1:8001/mcp"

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


server = MCPServer(
    name="inventory-ops",
    version="1.0.0",
    instructions="Inventory Operations server. Provides stock availability operations.",
    token_verifier=StaticTokenVerifier(),
    auth=AuthSettings(
        issuer_url=AnyHttpUrl("https://meridian.local"),
        resource_server_url=AnyHttpUrl(RESOURCE_URL),
        required_scopes=["read"],
        validate_token_resource=True,
    ),
)


@server.tool(description="Check stock availability for one SKU.")
def inventory_check_stock(sku: str) -> dict:
    access_token = get_access_token()

    if access_token is None:
        raise PermissionError("Authentication required.")

    from desk import tools as business_tools
    return business_tools.check_stock(sku)


@server.tool(description="Check stock availability for multiple SKUs.")
def inventory_check_stock_bulk(skus: list[str]) -> dict:
    access_token = get_access_token()

    if access_token is None:
        raise PermissionError("Authentication required.")

    from desk import tools as business_tools
    return business_tools.check_stock_bulk(skus)


if __name__ == "__main__":
    asyncio.run(
        server.run_streamable_http_async(
            host="127.0.0.1",
            port=8001,
            streamable_http_path="/mcp",
            stateless_http=True,
        )
    )