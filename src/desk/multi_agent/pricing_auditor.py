import csv
from pathlib import Path
from .schemas import PricingFinding


class PricingAuditor:
    system_prompt = "You are a pricing auditor. Compare order line prices with the catalog and cite source data."
    tools = ("read_order_batch", "read_catalog",)

    def __init__(self, catalog_path: Path):
        self.catalog_path = Path(catalog_path)
        self.catalog = {r["sku"].strip().upper(): r for r in csv.DictReader(self.catalog_path.open(encoding="utf-8"))}

    def audit(self, batch_id: str, orders: list[dict]) -> dict:
        findings = []
        for order in orders:
            for item in order.get("items", []):
                sku = item["sku"].strip().upper(); product = self.catalog.get(sku)
                if not product: continue
                actual = float(item["unit_price"]); expected = float(product["unit_price"])
                difference = round(actual - expected, 2)
                if abs(difference) > 0.005:
                    findings.append(PricingFinding(order["order_id"], sku, expected, actual, difference, f"catalog.csv:{sku}; orders.db:{order['order_id']}").to_dict())
        return {"agent": "pricing-auditor", "batch_id": batch_id, "findings": findings}
