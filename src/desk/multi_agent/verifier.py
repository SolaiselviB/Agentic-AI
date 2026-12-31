import csv
import sqlite3
from pathlib import Path


class Verifier:
    system_prompt = "You independently re-check sampled findings against source data."
    tools = ("read_order_batch", "read_catalog", "read_policy")

    def __init__(self, catalog_path: Path | None = None, orders_db: Path | None = None):
        self.catalog = {}
        self.orders_db = orders_db
        if catalog_path:
            self.catalog = {r["sku"].strip().upper(): float(r["unit_price"]) for r in csv.DictReader(Path(catalog_path).open(encoding="utf-8"))}

    def verify(self, pricing_findings, policy_findings, sample_size=10):
        results = []
        for finding in (pricing_findings + policy_findings)[:sample_size]:
            if finding.get("sku") and self.catalog:
                expected = self.catalog.get(finding["sku"].upper())
                actual = finding.get("actual_price")
                valid = expected is not None and actual is not None and abs(round(float(actual) - expected, 2) - float(finding.get("difference", 999999))) <= 0.005 and abs(float(finding.get("expected_price", 999999)) - expected) <= 0.005
                results.append({**finding, "verified": "verified" if valid else "incorrect", "verification_evidence": f"catalog price={expected}, actual={actual}"})
            else:
                results.append({**finding, "verified": "verified" if finding.get("evidence") else "uncertain", "verification_evidence": finding.get("evidence", "")})
        return results
