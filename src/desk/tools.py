
import ast
import csv
import json
import logging
import operator
import sqlite3
import re
from datetime import datetime
from pathlib import Path

from desk.retrieval import retrieve_chunks

# Project data locations
ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "seed_data" / "orders.db"
CATALOG_PATH = ROOT / "seed_data" / "catalog.csv"

logger = logging.getLogger("desk.tools")


# --------------------------------------------------
# 1. GET ORDER
# --------------------------------------------------

def get_order(order_id: str) -> dict:
    """Fetch an order and its line items from SQLite."""

    if not isinstance(order_id, str) or not order_id.strip():
        raise ValueError("order_id must be a non-empty string")

    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row

        order = conn.execute(
            """
            SELECT id, customer_id, customer, status, order_date,
                   ship_date, delivery_date, carrier, tracking_number,
                   shipping_cost, total
            FROM orders
            WHERE id = ?
            """,
            (order_id.strip(),),
        ).fetchone()

        if order is None:
            return {"found": False, "order_id": order_id}

        items = conn.execute(
            """
            SELECT sku, quantity, unit_price, line_total
            FROM order_items
            WHERE order_id = ?
            """,
            (order_id.strip(),),
        ).fetchall()

    return {
        "found": True,
        "order": dict(order),
        "items": [dict(item) for item in items],
    }




def search_orders(customer_name: str) -> dict:
    """Find delivered customer orders taking more than five days to deliver."""

    if not isinstance(customer_name, str) or not customer_name.strip():
        raise ValueError("customer_name must be a non-empty string")

    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row

        rows = conn.execute(
            """
            SELECT
                o.id,
                o.customer_id,
                o.customer,
                o.status,
                o.order_date,
                o.delivery_date,
                CAST(
                    julianday(o.delivery_date) - julianday(o.order_date)
                    AS INTEGER
                ) AS days_to_deliver,
                c.contact_name,
                c.contact_email,
                oi.sku,
                oi.quantity
            FROM orders o
            JOIN customers c
                ON o.customer_id = c.customer_id
            LEFT JOIN order_items oi
                ON o.id = oi.order_id
            WHERE c.name LIKE ?
              AND LOWER(o.status) = 'delivered'
              AND o.delivery_date IS NOT NULL
              AND julianday(o.delivery_date) - julianday(o.order_date) > 5
            ORDER BY o.order_date, o.id
            """,
            (f"%{customer_name.strip()}%",),
        ).fetchall()

    results = {}

    for row in rows:
        order_id = row["id"]

        if order_id not in results:
            results[order_id] = {
                "order": {
                    "id": row["id"],
                    "customer_id": row["customer_id"],
                    "customer": row["customer"],
                    "status": row["status"],
                    "order_date": row["order_date"],
                    "delivery_date": row["delivery_date"],
                    "days_to_deliver": row["days_to_deliver"],
                    "contact_name": row["contact_name"],
                    "contact_email": row["contact_email"],
                },
                "items": [],
            }

        if row["sku"] is not None:
            results[order_id]["items"].append({
                "sku": row["sku"],
                "quantity": row["quantity"],
            })

    return {
        "customer_search": customer_name,
        "criteria": "Delivered orders taking more than 5 days",
        "count": len(results),
        "orders": list(results.values()),
    }




def draft_email(to: str, subject: str, body: str) -> dict:
    """Save an email draft to outbox. Never sends the email."""

    if not isinstance(to, str) or not to.strip() or "@" not in to:
        raise ValueError("A valid recipient email is required")

    if not isinstance(subject, str) or not subject.strip():
        raise ValueError("Subject must be non-empty")

    if not isinstance(body, str) or not body.strip():
        raise ValueError("Email body must be non-empty")

    outbox = ROOT / "outbox"
    outbox.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_subject = re.sub(r"[^a-zA-Z0-9_-]", "_", subject)[:40]

    file_path = outbox / f"{timestamp}_{safe_subject}.txt"

    content = (
        f"To: {to.strip()}\n"
        f"Subject: {subject.strip()}\n\n"
        f"{body.strip()}\n"
    )

    file_path.write_text(content, encoding="utf-8")

    return {
        "saved": True,
        "sent": False,
        "recipient": to.strip(),
        "subject": subject.strip(),
        "file_path": str(file_path),
    }


# --------------------------------------------------
# 2. SEARCH CATALOG
# --------------------------------------------------

def search_catalog(query: str, filters: dict) -> dict:
    """Search catalog products and apply optional filters."""

    if not isinstance(query, str):
        raise ValueError("query must be a string")

    if not isinstance(filters, dict):
        raise ValueError("filters must be an object")

    allowed_filters = {
        "category", "min_price", "max_price", "in_stock"
    }

    unknown = set(filters) - allowed_filters
    if unknown:
        raise ValueError(f"Unknown filters: {sorted(unknown)}")

    results = []

    with open(CATALOG_PATH, encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            search_text = " ".join(row.values()).lower()

            if query.strip() and query.lower() not in search_text:
                continue

            price = float(row["unit_price"])
            stock = int(row["stock"])

            category = filters.get("category")
            if category and category.lower() not in row["category"].lower():
                continue

            min_price = filters.get("min_price")
            if min_price is not None and price < float(min_price):
                continue

            max_price = filters.get("max_price")
            if max_price is not None and price > float(max_price):
                continue

            in_stock = filters.get("in_stock")
            if in_stock is True and stock <= 0:
                continue
            if in_stock is False and stock > 0:
                continue

            results.append({
                "sku": row["sku"],
                "name": row["name"],
                "category": row["category"],
                "unit_price": price,
                "stock": stock,
                "specs": row["specs"],
            })

    return {"count": len(results), "products": results[:20]}


# --------------------------------------------------
# 3. CHECK STOCK
# --------------------------------------------------

def check_stock(sku: str) -> dict:
    """Check the current catalog stock for a SKU."""

    if not isinstance(sku, str) or not sku.strip():
        raise ValueError("sku must be a non-empty string")

    with open(CATALOG_PATH, encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            if row["sku"].upper() == sku.strip().upper():
                stock = int(row["stock"])
                return {
                    "found": True,
                    "sku": row["sku"],
                    "product": row["name"],
                    "stock": stock,
                    "in_stock": stock > 0,
                }

    return {"found": False, "sku": sku}



def check_stock_bulk(skus: list[str]) -> dict:
    """Check current catalog stock for multiple SKUs in one CSV read."""

    if not isinstance(skus, list) or not skus:
        raise ValueError("skus must be a non-empty list")

    if any(not isinstance(sku, str) or not sku.strip() for sku in skus):
        raise ValueError("Every SKU must be a non-empty string")

    # Remove duplicate SKUs, ignoring capitalization.
    unique_skus = list({
        sku.strip().upper(): sku.strip()
        for sku in skus
    }.values())

    requested = {sku.upper() for sku in unique_skus}
    results = {}

    # Read the catalog only once.
    with open(CATALOG_PATH, encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            catalog_sku = row["sku"].strip().upper()

            if catalog_sku in requested:
                stock = int(row["stock"])
                results[catalog_sku] = {
                    "found": True,
                    "sku": row["sku"],
                    "product": row["name"],
                    "stock": stock,
                    "in_stock": stock > 0,
                }

    # Include requested SKUs that were not found.
    for sku in unique_skus:
        key = sku.upper()
        if key not in results:
            results[key] = {
                "found": False,
                "sku": sku,
            }

    return {
        "requested_count": len(skus),
        "unique_count": len(unique_skus),
        "results": list(results.values()),
    }
    
    
# --------------------------------------------------
# 4. SAFE CALCULATOR
# --------------------------------------------------

_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _evaluate_node(node):
    """Evaluate only explicitly permitted arithmetic AST nodes."""


        # Allow multiple arithmetic expressions in a list or tuple.
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_evaluate_node(item) for item in node.elts]
    
    
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value

    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        left = _evaluate_node(node.left)
        right = _evaluate_node(node.right)

        if isinstance(node.op, ast.Pow) and abs(right) > 10:
            raise ValueError("Exponent is too large")

        result = _OPERATORS[type(node.op)](left, right)

        if abs(result) > 1e100:
            raise ValueError("Result is too large")

        return result

    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_evaluate_node(node.operand))

    raise ValueError("Only basic arithmetic is allowed")


def calculate(expression: str) -> dict:
    """Safely calculate an arithmetic expression without eval()."""

    if not isinstance(expression, str) or not expression.strip():
        raise ValueError("expression must be a non-empty string")

    if len(expression) > 200:
        raise ValueError("Expression is too long")

    tree = ast.parse(expression, mode="eval")
    result = _evaluate_node(tree.body)

    return {
        "expression": expression,
        "result": result,
    }


# --------------------------------------------------
# 5. SEARCH POLICIES
# --------------------------------------------------

def search_policies(query: str) -> dict:
    """Retrieve relevant policy chunks using existing RAG."""

    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty string")

    chunks = retrieve_chunks(
        query,
        top_k=5,
        use_bm25=True,
        use_reranking=False,
    )

    return {
        "count": len(chunks),
        "policies": [
            {
                "source": chunk["source"],
                "citation": chunk.get(
                    "citation",
                    f"[{chunk['source']}#{chunk['chunk_index'] + 1}]"
                ),
                "content": chunk["content"],
            }
            for chunk in chunks
        ],
    }


# --------------------------------------------------
# TOOL JSON SCHEMAS
# --------------------------------------------------

TOOL_SCHEMAS = [
    {
        "type": "function",
        "name": "get_order",
        "description": "Get an order's status, delivery details, and line items using its order ID.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string"}
            },
            "required": ["order_id"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "search_catalog",
        "description": "Search products by name, SKU, category, or specifications. Apply optional price, category, and stock filters.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "filters": {
                    "type": "object",
                    "properties": {
                        "category": {"type": ["string", "null"]},
                        "min_price": {"type": ["number", "null"]},
                        "max_price": {"type": ["number", "null"]},
                        "in_stock": {"type": ["boolean", "null"]},
                    },
                    "required": [
                        "category", "min_price", "max_price", "in_stock"
                    ],
                    "additionalProperties": False,
                },
            },
            "required": ["query", "filters"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "check_stock",
        "description": "Check the current available stock quantity for a product SKU.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "sku": {"type": "string"}
            },
            "required": ["sku"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "calculate",
        "description": "Calculate arithmetic accurately. Use this for totals, percentages, discounts, and other numerical calculations.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {"type": "string"}
            },
            "required": ["expression"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "search_policies",
        "description": "Search Meridian Supply Co. policy documents and return relevant policy excerpts with citations.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"}
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    
    {
        "type": "function",
        "name": "search_orders",
        "description": "Find orders for a customer by customer name. Returns order details and line items. Use this when the customer name is known but order IDs are not.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {"type": "string"}
            },
            "required": ["customer_name"],
            "additionalProperties": False,
        },
    },

    {
        "type": "function",
        "name": "draft_email",
        "description": "Create and save an email draft to the outbox folder. Never send emails. Use this to prepare customer communication.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"}
            },
            "required": ["to", "subject", "body"],
            "additionalProperties": False,
        },
    },
    
    {
        "type": "function",
        "name": "check_stock_bulk",
        "description": (
            "Check current stock for multiple product SKUs in one call. "
            "Use this when checking stock for several orders or products."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "skus": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of product SKUs to check."
                }
            },
            "required": ["skus"],
            "additionalProperties": False
        },
        "strict": True
    },

]


# --------------------------------------------------
# TOOL DISPATCHER
# --------------------------------------------------

TOOL_FUNCTIONS = {
    "get_order": get_order,
    "search_catalog": search_catalog,
    "check_stock": check_stock,
    "calculate": calculate,
    "search_policies": search_policies,
    "search_orders": search_orders,
    "draft_email": draft_email,
    "check_stock_bulk": check_stock_bulk,
}


def execute_tool(name: str, arguments: str) -> dict:
    """Validate, execute, and log one model-requested tool."""

    logger.info("Tool requested: %s | Arguments: %s", name, arguments)

    print(f"\n[TOOL CALL] {name}: {arguments}")
    
    try:
        if name not in TOOL_FUNCTIONS:
            raise ValueError(f"Unknown tool: {name}")

        if not isinstance(arguments, str):
            raise ValueError("Tool arguments must be JSON text")

        args = json.loads(arguments)

        if not isinstance(args, dict):
            raise ValueError("Tool arguments must be a JSON object")

        function = TOOL_FUNCTIONS[name]

        expected = {
            "get_order": {"order_id"},
            "search_catalog": {"query", "filters"},
            "check_stock": {"sku"},
            "calculate": {"expression"},
            "search_policies": {"query"},
            "search_orders": {"customer_name"},
            "draft_email": {"to", "subject", "body"},
            "check_stock_bulk": {"skus"},
        }[name]

        if set(args) != expected:
            raise ValueError(
                f"Expected arguments {sorted(expected)}, "
                f"received {sorted(args)}"
            )

        result = function(**args)

        logger.info("Tool completed: %s", name)
        logger.info("Tool result: %s", result)
        return {"ok": True, "result": result}

    except Exception as error:
        logger.exception("Tool failed: %s", name)

        return {
            "ok": False,
            "error": {
                "type": type(error).__name__,
                "message": str(error),
            },
        }
