from __future__ import annotations

import os
from urllib.parse import quote_plus
from typing import Any

from backend.models import (
    CatalogSKU,
    Customer,
    LineItemInput,
    QuoteCalculationResult,
    QuoteLineResult,
)

# Seller Profile (Demo SME)
SELLER_NAME = os.getenv("SELLER_NAME", "Krsna Packaging & Industrial Pvt Ltd (Demo SME)")
SELLER_ADDRESS = os.getenv("SELLER_ADDRESS", "Pune, Maharashtra 411030")
SELLER_STATE_CODE = os.getenv("SELLER_STATE_CODE", "27")
SELLER_GSTIN = os.getenv("SELLER_GSTIN", "27AABCK1234F1Z5")
SELLER_UPI_ID = os.getenv("SELLER_UPI_ID", "krsnapackaging.demo@upi")


def _to_sku_model(item: CatalogSKU | dict[str, Any]) -> CatalogSKU:
    return item if isinstance(item, CatalogSKU) else CatalogSKU(**item)


def _to_customer_model(cust: Customer | dict[str, Any]) -> Customer:
    return cust if isinstance(cust, Customer) else Customer(**cust)


def _to_line_model(line: LineItemInput | dict[str, Any]) -> LineItemInput:
    return line if isinstance(line, LineItemInput) else LineItemInput(**line)


def calculate_quote(
    quote_id: str,
    customer: Customer | dict[str, Any],
    lines: list[LineItemInput | dict[str, Any]],
    catalog_by_sku: dict[str, CatalogSKU | dict[str, Any]],
    merchant_upi: str = SELLER_UPI_ID,
    merchant_name: str = SELLER_NAME,
    seller_state_code: str = SELLER_STATE_CODE,
) -> QuoteCalculationResult:
    """Deterministic GST, margin, credit, and UPI calculation engine.

    Never delegates arithmetic to an LLM. All monetary values are rounded to 2 decimals.
    """
    cust = _to_customer_model(customer)
    flags: list[str] = []
    calculated_lines: list[QuoteLineResult] = []

    total_subtotal = 0.0
    total_tax = 0.0
    total_cost = 0.0

    for raw_line in lines:
        req = _to_line_model(raw_line)
        sku_code = req.sku.strip().upper()
        sku_entry = catalog_by_sku.get(sku_code)

        if sku_entry is None:
            flags.append(f"UNKNOWN_SKU: {sku_code}")
            continue

        sku_obj = _to_sku_model(sku_entry)

        if req.qty < sku_obj.moq:
            flags.append(f"BELOW_MOQ: {sku_code} (min {sku_obj.moq}, got {req.qty})")

        net_unit_price = round(sku_obj.list_price * (1 - req.discount_pct / 100.0), 2)
        line_subtotal = round(net_unit_price * req.qty, 2)
        line_cost = round(sku_obj.cost_price * req.qty, 2)
        line_tax = round(line_subtotal * (sku_obj.gst_rate_pct / 100.0), 2)
        line_total = round(line_subtotal + line_tax, 2)

        if net_unit_price <= 0:
            gross_margin_pct = 0.0
        else:
            gross_margin_pct = round(
                ((net_unit_price - sku_obj.cost_price) / net_unit_price) * 100.0, 2
            )

        if gross_margin_pct < sku_obj.min_margin_pct:
            flags.append(
                f"LOW_MARGIN: {sku_code} at {gross_margin_pct}% (floor {sku_obj.min_margin_pct}%)"
            )

        total_subtotal = round(total_subtotal + line_subtotal, 2)
        total_tax = round(total_tax + line_tax, 2)
        total_cost = round(total_cost + line_cost, 2)

        calculated_lines.append(
            QuoteLineResult(
                sku=sku_code,
                name=sku_obj.name,
                hsn_code=sku_obj.hsn_code,
                unit=sku_obj.unit,
                qty=req.qty,
                list_price=round(sku_obj.list_price, 2),
                cost_price=round(sku_obj.cost_price, 2),
                discount_pct=round(req.discount_pct, 2),
                net_unit_price=net_unit_price,
                line_subtotal=line_subtotal,
                line_cost=line_cost,
                gst_rate_pct=round(sku_obj.gst_rate_pct, 2),
                line_tax=line_tax,
                line_total=line_total,
                gross_margin_pct=gross_margin_pct,
            )
        )

    if total_subtotal > 0:
        overall_margin_pct = round(
            ((total_subtotal - total_cost) / total_subtotal) * 100.0, 2
        )
    else:
        overall_margin_pct = 0.0

    # GST split: Intra-state (CGST + SGST) vs Inter-state (IGST)
    if str(cust.state_code).strip() == str(seller_state_code).strip():
        cgst = round(total_tax / 2.0, 2)
        sgst = round(total_tax - cgst, 2)
        igst = 0.0
    else:
        cgst = 0.0
        sgst = 0.0
        igst = round(total_tax, 2)

    grand_total = round(total_subtotal + cgst + sgst + igst, 2)

    # Credit & Overdue Guardrails
    payment_terms = "Net-30"
    advance_pct = 0.30
    projected_exposure = round(cust.current_unpaid_balance + grand_total, 2)

    if bool(cust.has_overdue_60_plus):
        flags.append("OVERDUE_60_PLUS")
        payment_terms = "100% Advance"
        advance_pct = 1.0
    elif projected_exposure > cust.credit_limit:
        flags.append("CREDIT_LIMIT_EXCEEDED")
        payment_terms = "50% Advance"
        advance_pct = 0.50

    advance_amount = round(grand_total * advance_pct, 2)

    upi_uri = (
        f"upi://pay?pa={quote_plus(merchant_upi)}"
        f"&pn={quote_plus(merchant_name)}"
        f"&am={advance_amount:.2f}"
        f"&cu=INR"
        f"&tn={quote_plus(quote_id)}"
    )

    approval_required = len(flags) > 0

    return QuoteCalculationResult(
        quote_id=quote_id,
        customer_id=cust.id,
        line_items=calculated_lines,
        subtotal=total_subtotal,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
        grand_total=grand_total,
        overall_margin_pct=overall_margin_pct,
        payment_terms=payment_terms,
        advance_pct=advance_pct,
        advance_amount=advance_amount,
        approval_required=approval_required,
        approval_flags=flags,
        upi_uri=upi_uri,
    )
