from __future__ import annotations

from backend.llm_service import _extract_rule_based
from backend.models import CatalogSKU, Customer


def test_hinglish_rule_fallback_extracts_100_rolls_and_12_pct_discount():
    customer = Customer(
        id="CUST-02",
        company_name="Sakha Global EXIM",
        contact_name="Rajesh Patel",
        phone="+91-98250-00202",
        email="sourcing@sakhaglobal.demo",
        city="Ahmedabad",
        state_name="Gujarat",
        state_code="24",
        gstin="24AABCS2002B1Z8",
        preferred_lang="hi",
        credit_limit=300000.0,
        current_unpaid_balance=110000.0,
        has_overdue_60_plus=0,
    )
    catalog = {
        "STR-FILM-500": CatalogSKU(
            sku="STR-FILM-500",
            name="Machine Stretch Film Roll (500mm x 1500m 23mic)",
            category="Stretch & Shrink Film",
            unit="rolls",
            hsn_code="3920",
            cost_price=760.0,
            list_price=980.0,
            min_margin_pct=15.0,
            moq=50,
            gst_rate_pct=18.0,
        )
    }

    msg = (
        "Namaste bhai, humein 100 rolls STR-FILM-500 chahiye "
        "Ahmedabad ke liye urgent. 12% discount milega kya? Jaldi quote bhejo."
    )
    res = _extract_rule_based(msg, customer, catalog)

    assert res.extraction_mode == "rule_fallback"
    assert res.detected_lang == "hi"
    assert res.urgency == "high"
    assert len(res.requested_lines) == 1
    assert res.requested_lines[0].sku == "STR-FILM-500"
    assert res.requested_lines[0].qty == 100
    assert res.requested_lines[0].discount_pct == 12.0
    assert "exact_quantity" not in res.missing_fields
