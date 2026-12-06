
import asyncio
import sqlite3

from pydantic import AnyHttpUrl

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings

from desk.tools import DB_PATH


RESOURCE_URL = "http://127.0.0.1:8002/mcp"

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
    name="customer-analytics",
    version="1.0.0",
    instructions="Customer analytics server. Provides read-only customer and customer-order analysis.",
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

def require_write_auth():
    token = get_access_token()

    if token is None:
        raise PermissionError("Authentication required.")

    if "write" not in token.scopes:
        raise PermissionError("Write permission required.")

@server.tool(description="Return the total number of customers.")
def customer_count() -> dict:
    require_auth()
    rows = query_db("SELECT COUNT(*) AS total_customers FROM customers")
    return rows[0]


@server.tool(description="List customers with a configurable result limit.")
def list_customers(limit: int = 20) -> dict:
    require_auth()
    limit = max(1, min(limit, 100))
    rows = query_db(
        "SELECT customer_id, name, contact_name, payment_terms "
        "FROM customers ORDER BY name LIMIT ?",
        (limit,),
    )
    return {"customers": rows, "count": len(rows)}


@server.tool(description="Get customer details using the customer ID.")
def get_customer(customer_id: str) -> dict:
    require_auth()
    rows = query_db(
        "SELECT * FROM customers WHERE customer_id = ?",
        (customer_id,),
    )
    return rows[0] if rows else {"error": "Customer not found"}


@server.tool(description="Search customers by name or contact name.")
def search_customers(query: str) -> dict:
    require_auth()
    pattern = f"%{query}%"
    rows = query_db(
        "SELECT customer_id, name, contact_name, contact_email "
        "FROM customers WHERE name LIKE ? OR contact_name LIKE ? "
        "ORDER BY name LIMIT 100",
        (pattern, pattern),
    )
    return {"customers": rows, "count": len(rows)}


@server.tool(description="Summarize order count, spending, and average order value for a customer.")
def customer_order_summary(customer_id: str) -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT c.customer_id, c.name,
               COUNT(o.id) AS order_count,
               COALESCE(SUM(o.total), 0) AS total_spend,
               COALESCE(AVG(o.total), 0) AS average_order_value
        FROM customers c
        LEFT JOIN orders o ON o.customer_id = c.customer_id
        WHERE c.customer_id = ?
        GROUP BY c.customer_id, c.name
        """,
        (customer_id,),
    )
    return rows[0] if rows else {"error": "Customer not found"}


@server.tool(description="List orders belonging to a customer.")
def customer_orders(customer_id: str, limit: int = 20) -> dict:
    require_auth()
    limit = max(1, min(limit, 100))
    rows = query_db(
        """
        SELECT id, status, order_date, ship_date, delivery_date,
               carrier, total
        FROM orders
        WHERE customer_id = ?
        ORDER BY order_date DESC
        LIMIT ?
        """,
        (customer_id, limit),
    )
    return {"orders": rows, "count": len(rows)}


@server.tool(description="Break down one customer's orders by status.")
def customer_status_breakdown(customer_id: str) -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT status, COUNT(*) AS order_count
        FROM orders
        WHERE customer_id = ?
        GROUP BY status
        ORDER BY order_count DESC
        """,
        (customer_id,),
    )
    return {"status_breakdown": rows}


@server.tool(description="Rank customers by total order revenue.")
def top_customers_by_revenue(limit: int = 10) -> dict:
    require_auth()
    limit = max(1, min(limit, 100))
    rows = query_db(
        """
        SELECT c.customer_id, c.name,
               COUNT(o.id) AS order_count,
               SUM(o.total) AS total_revenue
        FROM customers c
        JOIN orders o ON o.customer_id = c.customer_id
        GROUP BY c.customer_id, c.name
        ORDER BY total_revenue DESC
        LIMIT ?
        """,
        (limit,),
    )
    return {"top_customers": rows}


@server.tool(description="Find customers who have no orders.")
def customers_without_orders() -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT c.customer_id, c.name
        FROM customers c
        LEFT JOIN orders o ON o.customer_id = c.customer_id
        WHERE o.id IS NULL
        ORDER BY c.name
        """
    )
    return {"customers": rows, "count": len(rows)}


@server.tool(description="Summarize products and quantities purchased by a customer.")
def customer_product_summary(customer_id: str) -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT oi.sku,
               SUM(oi.quantity) AS total_quantity,
               SUM(oi.line_total) AS total_spend
        FROM order_items oi
        JOIN orders o ON o.id = oi.order_id
        WHERE o.customer_id = ?
        GROUP BY oi.sku
        ORDER BY total_quantity DESC
        LIMIT 100
        """,
        (customer_id,),
    )
    return {"products": rows}


@server.tool(description="Summarize delivery time for a customer's delivered orders.")
def customer_delivery_summary(customer_id: str) -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT COUNT(*) AS delivered_orders,
               AVG(julianday(delivery_date) - julianday(order_date))
                   AS average_days_to_deliver
        FROM orders
        WHERE customer_id = ?
          AND status = 'delivered'
          AND delivery_date IS NOT NULL
        """,
        (customer_id,),
    )
    return rows[0]


@server.tool(description="Summarize the number of customers under each payment term.")
def customer_payment_terms_summary() -> dict:
    require_auth()
    rows = query_db(
        """
        SELECT payment_terms, COUNT(*) AS customer_count
        FROM customers
        GROUP BY payment_terms
        ORDER BY customer_count DESC
        """
    )
    return {"payment_terms": rows}


@server.tool(description="Find the most recent orders across all customers.")
def recent_customer_orders(limit: int = 20) -> dict:
    require_auth()
    limit = max(1, min(limit, 100))
    rows = query_db(
        """
        SELECT o.id, c.name AS customer, o.status,
               o.order_date, o.total
        FROM orders o
        JOIN customers c ON c.customer_id = o.customer_id
        ORDER BY o.order_date DESC
        LIMIT ?
        """,
        (limit,),
    )
    return {"recent_orders": rows}


@server.tool(description="Count orders placed by a customer.")
def customer_order_count(customer_id: str) -> dict:
    require_auth()
    rows = query_db(
        "SELECT COUNT(*) AS order_count FROM orders WHERE customer_id = ?",
        (customer_id,),
    )
    return rows[0]



def ensure_memory_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS customer_memory (
            memory_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id TEXT NOT NULL,
            memory_key TEXT NOT NULL,
            memory_value TEXT NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
            UNIQUE(customer_id, memory_key)
        )
    """)


@server.tool(description="Read saved preferences and facts for a customer.")
def read_customer_memory(customer_id: str) -> dict:
    require_auth()

    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        ensure_memory_table(conn)

        customer = conn.execute(
            "SELECT customer_id FROM customers WHERE customer_id = ?",
            (customer_id,),
        ).fetchone()

        if customer is None:
            return {"error": "Customer not found"}

        rows = conn.execute(
            """
            SELECT memory_key, memory_value, updated_at
            FROM customer_memory
            WHERE customer_id = ?
            ORDER BY memory_key
            """,
            (customer_id,),
        ).fetchall()

    return {
        "customer_id": customer_id,
        "memories": [dict(row) for row in rows],
    }


@server.tool(description="Save a new fact or preference for a customer.")
def write_customer_memory(
    customer_id: str,
    memory_key: str,
    memory_value: str,
) -> dict:
    require_write_auth()

    if not memory_key.strip() or not memory_value.strip():
        raise ValueError("Memory key and value cannot be empty.")

    with sqlite3.connect(DB_PATH) as conn:
        ensure_memory_table(conn)

        customer = conn.execute(
            "SELECT customer_id FROM customers WHERE customer_id = ?",
            (customer_id,),
        ).fetchone()

        if customer is None:
            return {"error": "Customer not found"}

        existing = conn.execute(
            """
            SELECT memory_id FROM customer_memory
            WHERE customer_id = ? AND memory_key = ?
            """,
            (customer_id, memory_key.strip()),
        ).fetchone()

        if existing:
            return {
                "error": "Memory already exists. Use update_customer_memory."
            }

        conn.execute(
            """
            INSERT INTO customer_memory
                (customer_id, memory_key, memory_value)
            VALUES (?, ?, ?)
            """,
            (customer_id, memory_key.strip(), memory_value.strip()),
        )

    return {"ok": True, "message": "Customer memory saved."}


@server.tool(description="Update an existing saved customer preference or fact.")
def update_customer_memory(
    customer_id: str,
    memory_key: str,
    memory_value: str,
) -> dict:
    require_write_auth()

    if not memory_key.strip() or not memory_value.strip():
        raise ValueError("Memory key and value cannot be empty.")

    with sqlite3.connect(DB_PATH) as conn:
        ensure_memory_table(conn)

        cursor = conn.execute(
            """
            UPDATE customer_memory
            SET memory_value = ?, updated_at = CURRENT_TIMESTAMP
            WHERE customer_id = ? AND memory_key = ?
            """,
            (memory_value.strip(), customer_id, memory_key.strip()),
        )

        if cursor.rowcount == 0:
            return {"error": "Memory not found. Write it first."}

    return {"ok": True, "message": "Customer memory updated."}



if __name__ == "__main__":
    asyncio.run(
        server.run_streamable_http_async(
            host="127.0.0.1",
            port=8002,
            streamable_http_path="/mcp",
            stateless_http=True,
        )
    )
