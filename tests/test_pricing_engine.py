from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from backend.models import CatalogSKU, Customer, LineItemInput
from backend.pricing_engine import calculate_quote


def _sample_catalog() -> dict[str, CatalogSKU]:
    return {
        "BOX-5PLY-M": CatalogSKU(
            sku="BOX-5PLY-M",
            name="5-Ply Corrugated Box (Medium)",
            category="Corrugated Boxes",
            unit="pcs",
            hsn_code="4819",
            cost_price=34.00,
            list_price=48.00,
            min_margin_pct=15.0,
            moq=150,
            gst_rate_pct=12.0,
        ),
        "STR-FILM-500": CatalogSKU(
            sku="STR-FILM-500",
            name="Machine Stretch Film Roll",
            category="Stretch & Shrink Film",
            unit="rolls",
            hsn_code="3920",
            cost_price=760.00,
            list_price=980.00,
            min_margin_pct=15.0,
            moq=50,
            gst_rate_pct=18.0,
        ),
    }


def _make_customer(
    *,
    state_code: str = "27",
    credit_limit: float = 500000.0,
    current_unpaid_balance: float = 80000.0,
    has_overdue_60_plus: int = 0,
) -> Customer:
    return Customer(
        id="CUST-TEST",
        company_name="Test Engineering Pvt Ltd",
        contact_name="Test Contact",
        phone="+91-90000-00000",
        email="test@example.demo",
        city="Pune",
        state_name="Maharashtra",
        state_code=state_code,
        gstin=f"{state_code}AABCT1234A1Z5",
        preferred_lang="en",
        credit_limit=credit_limit,
        current_unpaid_balance=current_unpaid_balance,
        has_overdue_60_plus=has_overdue_60_plus,
    )


def test_intrastate_cgst_sgst_split_exact_sum():
    catalog = _sample_catalog()
    customer = _make_customer(state_code="27")
    res = calculate_quote(
        "QT-INTRA-01",
        customer,
        [LineItemInput(sku="BOX-5PLY-M", qty=500, discount_pct=0.0)],
        catalog,
    )

    assert res.subtotal == 24000.00
    assert res.igst == 0.00
    assert res.cgst == 1440.00
    assert res.sgst == 1440.00
    assert round(res.cgst + res.sgst, 2) == 2880.00
    assert res.grand_total == 26880.00
    assert res.payment_terms == "Net-30"
    assert res.advance_pct == 0.30
    assert res.approval_required is False
    assert res.approval_flags == []


def test_interstate_igst_only():
    catalog = _sample_catalog()
    customer = _make_customer(state_code="24")
    res = calculate_quote(
        "QT-INTER-01",
        customer,
        [LineItemInput(sku="STR-FILM-500", qty=100, discount_pct=0.0)],
        catalog,
    )

    assert res.subtotal == 98000.00
    assert res.cgst == 0.00
    assert res.sgst == 0.00
    assert res.igst == 17640.00
    assert res.grand_total == 115640.00


def test_below_moq_and_low_margin_flags():
    catalog = _sample_catalog()
    customer = _make_customer(state_code="24")
    # 12% discount on STR-FILM-500: net = 862.40, cost = 760 -> margin ~11.87% (< 15%)
    # qty=20 is below MOQ=50
    res = calculate_quote(
        "QT-FLAG-01",
        customer,
        [LineItemInput(sku="STR-FILM-500", qty=20, discount_pct=12.0)],
        catalog,
    )

    assert res.approval_required is True
    assert any(f.startswith("BELOW_MOQ: STR-FILM-500") for f in res.approval_flags)
    assert any(f.startswith("LOW_MARGIN: STR-FILM-500") for f in res.approval_flags)
    assert res.overall_margin_pct < 15.0


def test_credit_limit_exceeded_shifts_to_50_pct_advance():
    catalog = _sample_catalog()
    # Credit limit 100,000, unpaid 80,000 -> projected exposure > 100,000
    customer = _make_customer(
        state_code="27",
        credit_limit=100000.0,
        current_unpaid_balance=80000.0,
        has_overdue_60_plus=0,
    )
    res = calculate_quote(
        "QT-CRED-01",
        customer,
        [LineItemInput(sku="BOX-5PLY-M", qty=500, discount_pct=0.0)],
        catalog,
    )

    assert "CREDIT_LIMIT_EXCEEDED" in res.approval_flags
    assert res.payment_terms == "50% Advance"
    assert res.advance_pct == 0.50
    assert res.advance_amount == round(res.grand_total * 0.50, 2)
    assert res.approval_required is True


def test_overdue_60_plus_shifts_to_100_pct_advance():
    catalog = _sample_catalog()
    customer = _make_customer(
        state_code="27",
        credit_limit=500000.0,
        current_unpaid_balance=175000.0,
        has_overdue_60_plus=1,
    )
    res = calculate_quote(
        "QT-OVERDUE-01",
        customer,
        [LineItemInput(sku="BOX-5PLY-M", qty=200, discount_pct=0.0)],
        catalog,
    )

    assert "OVERDUE_60_PLUS" in res.approval_flags
    assert res.payment_terms == "100% Advance"
    assert res.advance_pct == 1.0
    assert res.advance_amount == res.grand_total
    assert res.approval_required is True


def test_upi_uri_format_and_2_decimal_advance():
    catalog = _sample_catalog()
    customer = _make_customer(state_code="27")
    res = calculate_quote(
        "QT-UPI-01",
        customer,
        [LineItemInput(sku="BOX-5PLY-M", qty=500, discount_pct=0.0)],
        catalog,
        merchant_upi="krsnapackaging.demo@upi",
        merchant_name="Krsna Packaging & Industrial Pvt Ltd (Demo SME)",
    )

    parsed = urlparse(res.upi_uri)
    assert parsed.scheme == "upi"
    assert parsed.netloc == "pay"
    qs = parse_qs(parsed.query)
    assert qs["pa"] == ["krsnapackaging.demo@upi"]
    assert qs["pn"] == ["Krsna Packaging & Industrial Pvt Ltd (Demo SME)"]
    assert qs["cu"] == ["INR"]
    assert qs["tn"] == ["QT-UPI-01"]
    assert qs["am"] == [f"{res.advance_amount:.2f}"]
