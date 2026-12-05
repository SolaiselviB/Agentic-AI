
import asyncio
import sqlite3

from pydantic import AnyHttpUrl

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings

from desk.tools import DB_PATH


RESOURCE_URL = "http://127.0.0.1:8003/mcp"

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
    name="operations-analytics",
    version="1.0.0",
    instructions="Read-only operational analytics and order reporting.",
    token_verifier=StaticTokenVerifier(),
    auth=AuthSettings(
        issuer_url=AnyHttpUrl("https://meridian.local"),
        resource_server_url=AnyHttpUrl(RESOURCE_URL),
        required_scopes=["read"],
        validate_token_resource=True,
    ),
)


def query_db(sql: str, params: tuple = ()) -> list[dict]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def require_auth():
    if get_access_token() is None:
        raise PermissionError("Authentication required.")


@server.tool(description="Return the total number of orders.")
def operations_order_count() -> dict:
    require_auth()
    return query_db("SELECT COUNT(*) AS total_orders FROM orders")[0]


@server.tool(description="Count orders grouped by status.")
def operations_status_summary() -> dict:
    require_auth()
    rows = query_db(
        "SELECT status, COUNT(*) AS order_count "
        "FROM orders GROUP BY status ORDER BY order_count DESC"
    )
    return {"status_summary": rows}


@server.tool(description="Calculate total revenue from all orders.")
def operations_total_revenue() -> dict:
    require_auth()
    return query_db(
        "SELECT COALESCE(SUM(total), 0) AS total_revenue FROM orders"
    )[0]


@server.tool(description="Calculate average order value.")
def operations_average_order_value() -> dict:
    require_auth()
    return query_db(
        "SELECT COALESCE(AVG(total), 0) AS average_order_value FROM orders"
    )[0]


@server.tool(description="Find the highest-value orders.")
def operations_top_orders(limit: int = 10) -> dict:
    require_auth()
    limit = max(1, min(limit, 100))
    rows = query_db(
        """
        SELECT id, customer, status, total, order_date
        FROM orders
        ORDER BY total DESC
        LIMIT ?
        """,
        (limit,),
    )
    return {"top_orders": rows}


@server.tool(description="Find orders that have not been delivered or cancelled.")
def operations_open_orders(limit: int = 100) -> dict:
    require_auth()
    limit = max(1, min(limit, 200))
    rows = query_db(
        """
        SELECT id, customer, status, order_date, ship_date, total
        FROM orders
        WHERE LOWER(status) NOT IN ('delivered', 'cancelled')
        ORDER BY order_date
        LIMIT ?
        """,
        (limit,),
    )
    return {"open_orders": rows, "count": len(rows)}


@server.tool(description="Find delivered orders and calculate their delivery duration.")
def operations_delivery_durations(limit: int = 100) -> dict:
    require_auth()
    limit = max(1, min(limit, 200))
    rows = query_db(
        """
        SELECT id, customer, order_date, delivery_date,
               julianday(delivery_date) - julianday(order_date)
                   AS delivery_days
        FROM orders
        WHERE LOWER(status) = 'delivered'
          AND delivery_date IS NOT NULL
        ORDER BY delivery_days DESC
        LIMIT ?
        """,
        (limit,),
    )
    return {"delivery_durations": rows}


@server.tool(description="Find delivered orders taking longer than a specified number of days.")
def operations_slow_deliveries(min_days: int = 5) -> dict:
    require_auth()
    min_days = max(0, min(min_days, 365))
    rows = query_db(
        """
        SELECT id, customer, order_date, delivery_date,
               julianday(delivery_date) - julianday(order_date)
                   AS delivery_days
        FROM orders
        WHERE LOWER(status) = 'delivered'
          AND delivery_date IS NOT NULL
          AND julianday(delivery_date) - julianday(order_date) > ?
        ORDER BY delivery_days DESC
        """,
        (min_days,),
    )
    return {"slow_deliveries": rows, "count": len(rows)}


@server.tool(description="Summarize orders and revenue by shipping carrier.")
def operations_carrier_summary() -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT carrier, COUNT(*) AS order_count,
               COALESCE(SUM(total), 0) AS total_revenue
        FROM orders
        GROUP BY carrier
        ORDER BY order_count DESC
        """
    )
    return {"carrier_summary": rows}


@server.tool(description="Summarize shipping costs by carrier.")
def operations_shipping_cost_summary() -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT carrier, COUNT(*) AS order_count,
               COALESCE(SUM(shipping_cost), 0) AS total_shipping_cost,
               COALESCE(AVG(shipping_cost), 0) AS average_shipping_cost
        FROM orders
        GROUP BY carrier
        ORDER BY total_shipping_cost DESC
        """
    )
    return {"shipping_cost_summary": rows}


@server.tool(description="Summarize orders by order date.")
def operations_daily_order_volume() -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT order_date, COUNT(*) AS order_count,
               COALESCE(SUM(total), 0) AS revenue
        FROM orders
        GROUP BY order_date
        ORDER BY order_date
        """
    )
    return {"daily_order_volume": rows}


@server.tool(description="Find orders that have no delivery date.")
def operations_missing_delivery_dates() -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT id, customer, status, order_date, ship_date
        FROM orders
        WHERE delivery_date IS NULL OR delivery_date = ''
        ORDER BY order_date
        """
    )
    return {"orders": rows, "count": len(rows)}


@server.tool(description="Summarize the quantity and revenue of the most frequently ordered SKUs.")
def operations_top_skus(limit: int = 10) -> dict:
    require_auth()
    limit = max(1, min(limit, 100))
    rows = query_db(
        """
        SELECT sku, SUM(quantity) AS total_quantity,
               SUM(line_total) AS total_revenue
        FROM order_items
        GROUP BY sku
        ORDER BY total_quantity DESC
        LIMIT ?
        """,
        (limit,),
    )
    return {"top_skus": rows}


if __name__ == "__main__":
    asyncio.run(
        server.run_streamable_http_async(
            host="127.0.0.1",
            port=8003,
            streamable_http_path="/mcp",
            stateless_http=True,
        )
    )
