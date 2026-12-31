"""Gemini-backed specialist judgements with deterministic guardrails."""

from dataclasses import dataclass, field
from typing import Any, Type
from pydantic import BaseModel, Field, ConfigDict
import json
import os
import random

from desk.llm import MODEL, get_client


class Finding(BaseModel):
    """Minimum evidence contract for every model-produced finding."""
    model_config = ConfigDict(extra="allow")
    finding_type: str = "finding"
    order_id: str = Field(min_length=1)
    evidence: str = ""

class SpecialistResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    rationale: str = ""


class CustomerSummary(BaseModel):
    customer: str = Field(min_length=1)
    findings: list[dict[str, Any]] = Field(default_factory=list)

class CustomerSummaryResult(BaseModel):
    # A list has an explicit JSON shape; dynamic dict keys produce an empty
    # object schema that Gemini Developer API commonly answers with {}.
    summary: list[CustomerSummary] = Field(default_factory=list)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    available: bool = False

    @property
    def total_tokens(self):
        return self.input_tokens + self.output_tokens if self.available else None


@dataclass
class GeminiSpecialist:
    name: str
    system_prompt: str
    output_schema: Type[BaseModel]
    model: str = MODEL
    max_calls: int = 1
    max_tokens: int | None = None
    max_retries: int = 2
    client_factory: Any = get_client
    usage: Usage = field(default_factory=Usage)

    # max_tokens is a measured total input+output provider-token budget.

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.usage.calls >= self.max_calls:
            return {"findings": [], "partial": True, "error": "call budget exhausted", "usage": self.usage.__dict__}
        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        # This is deliberately an estimate (Gemini usage metadata remains the
        # only measured value). Refuse obviously oversized requests before the
        # provider call; reserve a small response allowance.
        estimated_input_tokens = (len(self.system_prompt) + len(serialized) + 3) // 4
        if self.max_tokens is not None and estimated_input_tokens >= self.max_tokens:
            return {"findings": [], "partial": True,
                    "error": f"estimated pre-call input budget exceeded ({estimated_input_tokens}>={self.max_tokens})",
                    "usage": self.usage.__dict__,
                    "estimated_pre_call_tokens": estimated_input_tokens}
        try:
            response = None
            last_error = None
            attempts = self.max_retries + 1
            for attempt in range(attempts):
                try:
                    response = self.client_factory().responses.parse(
                model=self.model,
                instructions=self.system_prompt,
                input=serialized,
                text_format=self.output_schema,
                max_output_tokens=(max(1, self.max_tokens - estimated_input_tokens) if self.max_tokens is not None else None),
                    )
                    break
                except Exception as exc:
                    last_error = exc
                    message = str(exc).upper()
                    if not any(token in message for token in ("429", "500", "502", "503", "504", "UNAVAILABLE", "TIMEOUT")):
                        raise
                    if attempt + 1 < attempts:
                        import time
                        base = min(float(os.getenv("GEMINI_RETRY_MAX_DELAY", "2")), 0.25 * (2 ** attempt))
                        time.sleep(random.uniform(0, base))
            if response is None:
                self.usage.calls += 1
                raise last_error or RuntimeError("provider call failed")
            self.usage.calls += 1
            usage = getattr(response, "usage", None)
            if usage and (getattr(usage, "input_tokens", 0) or getattr(usage, "output_tokens", 0)):
                self.usage.input_tokens += getattr(usage, "input_tokens", 0) or 0
                self.usage.output_tokens += getattr(usage, "output_tokens", 0) or 0
                self.usage.available = True
            parsed = response.output_parsed
            if parsed is None:
                raise ValueError("structured response was empty")
            # Re-validate even when a mock/provider returns a plain mapping.
            parsed = self.output_schema.model_validate(parsed)
            result = parsed.model_dump()
            if self.max_tokens is not None and self.usage.available and self.usage.total_tokens > self.max_tokens:
                return {**result, "partial": True, "error": f"measured token budget exceeded after provider call ({self.usage.total_tokens}>{self.max_tokens})", "usage": self.usage.__dict__}
            return {**result, "partial": False, "usage": self.usage.__dict__}
        except Exception as exc:
            return {"findings": [], "partial": True, "error": str(exc), "usage": self.usage.__dict__}


class PricingGeminiAgent(GeminiSpecialist):
    def __init__(self, **kwargs):
        max_calls = kwargs.pop("max_calls", 1)
        max_tokens = kwargs.pop("max_tokens", 12000)
        super().__init__("pricing", "You are a pricing auditor. Judge only the supplied compact order and catalog evidence. Never invent prices or evidence.", SpecialistResult, max_calls=max_calls, max_tokens=max_tokens, **kwargs)


class PolicyGeminiAgent(GeminiSpecialist):
    def __init__(self, **kwargs):
        max_calls = kwargs.pop("max_calls", 1)
        max_tokens = kwargs.pop("max_tokens", 12000)
        super().__init__("policy", "You are a policy auditor. Apply only the supplied dated policy excerpts and order facts. Return evidence-backed findings.", SpecialistResult, max_calls=max_calls, max_tokens=max_tokens, **kwargs)


class VerifierGeminiAgent(GeminiSpecialist):
    def __init__(self, **kwargs):
        max_calls = kwargs.pop("max_calls", 1)
        max_tokens = kwargs.pop("max_tokens", 8000)
        super().__init__("verifier", "You independently verify supplied findings. Mark only evidence-supported findings as verified.", SpecialistResult, max_calls=max_calls, max_tokens=max_tokens, **kwargs)


class SummariserGeminiAgent(GeminiSpecialist):
    def __init__(self, **kwargs):
        max_calls = kwargs.pop("max_calls", 1)
        max_tokens = kwargs.pop("max_tokens", 8000)
        super().__init__("summariser", "Return JSON matching the schema. The summary list is required and must contain one entry per supplied customer, with customer and findings fields. Group only supplied pricing, policy and verification findings; never return an empty list when deterministic_counts are nonzero. Preserve evidence references.", CustomerSummaryResult, max_calls=max_calls, max_tokens=max_tokens, **kwargs)
