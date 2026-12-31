from dataclasses import dataclass, asdict
from typing import Any


@dataclass
class PricingFinding:
    order_id: str
    sku: str
    expected_price: float
    actual_price: float
    difference: float
    evidence: str
    verified: str = "unverified"

    def to_dict(self): return asdict(self)


@dataclass
class PolicyFinding:
    order_id: str
    policy: str
    violation: str
    evidence: str
    verified: str = "unverified"

    def to_dict(self): return asdict(self)
