
from typing import Literal

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    sku: str | None = None
    description: str | None = None
    quantity: float | None = None
    unit: str | None = None


class OrderRequest(BaseModel):
    customer: str | None = None

    intent: Literal[
        "order",
        "status",
        "complaint",
        "return",
        "other"
    ]

    additional_intents: list[
        Literal["order", "status", "complaint", "return", "other"]
    ] = Field(default_factory=list)

    line_items: list[LineItem] = Field(default_factory=list)

    requested_date: str | None = None

    urgency: Literal[
        "low",
        "normal",
        "high",
        "urgent"
    ] = "normal"

    confidence: float = Field(ge=0, le=1)
