from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class Customer(BaseModel):
    id: str
    company_name: str
    contact_name: str
    phone: str
    email: str
    city: str
    state_name: str
    state_code: str
    gstin: str
    preferred_lang: Literal["en", "hi", "mr"]
    credit_limit: float
    current_unpaid_balance: float
    has_overdue_60_plus: int


class CatalogSKU(BaseModel):
    sku: str
    name: str
    category: str
    unit: str
    hsn_code: str
    cost_price: float
    list_price: float
    min_margin_pct: float
    moq: int
    gst_rate_pct: float


class LineItemInput(BaseModel):
    sku: str
    qty: int = Field(..., gt=0)
    discount_pct: float = Field(default=0.0, ge=0.0, le=100.0)


class QuoteLineResult(BaseModel):
    sku: str
    name: str
    hsn_code: str
    unit: str
    qty: int
    list_price: float
    cost_price: float
    discount_pct: float
    net_unit_price: float
    line_subtotal: float
    line_cost: float
    gst_rate_pct: float
    line_tax: float
    line_total: float
    gross_margin_pct: float


class QuoteCalculationResult(BaseModel):
    quote_id: str
    customer_id: str
    line_items: list[QuoteLineResult]
    subtotal: float
    cgst: float
    sgst: float
    igst: float
    grand_total: float
    overall_margin_pct: float
    payment_terms: str
    advance_pct: float
    advance_amount: float
    approval_required: bool
    approval_flags: list[str]
    upi_uri: str


class LeadIngestRequest(BaseModel):
    customer_id: str
    raw_message: str = Field(..., min_length=3)
    channel: Literal["whatsapp", "email", "web"] = "whatsapp"


class LeadStageUpdate(BaseModel):
    stage: Literal["new", "qualified", "quote_sent", "invoiced", "paid"]


class QuoteGenerateRequest(BaseModel):
    lead_id: str
    customer_id: str
    lines: list[LineItemInput] = Field(..., min_length=1)


class HealthResponse(BaseModel):
    status: str
    llm_configured: bool
    db_counts: dict[str, int]


class ExtractionPayload(BaseModel):
    detected_lang: Literal["en", "hi", "mr"]
    urgency: Literal["low", "medium", "high"]
    requested_lines: list[LineItemInput] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    reply_draft: str
    call_script: list[str]
    extraction_mode: Literal["llm", "rule_fallback"]
    notes: Optional[str] = None
