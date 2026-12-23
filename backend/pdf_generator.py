from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.models import Customer, QuoteCalculationResult
from backend.pricing_engine import SELLER_ADDRESS, SELLER_GSTIN, SELLER_NAME, SELLER_STATE_CODE

PDF_DIR = Path(__file__).resolve().parent / "generated_pdfs"
PDF_DIR.mkdir(parents=True, exist_ok=True)


def _inr(value: float) -> str:
    return f"INR {value:,.2f}"


def generate_proforma_pdf(
    quote: QuoteCalculationResult,
    customer: Customer,
    created_at: str | None = None,
) -> Path:
    """Generate a crisp A4 Proforma Invoice PDF with embedded UPI Advance QR code."""
    pdf_path = PDF_DIR / f"{quote.quote_id}.pdf"
    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )

    styles = getSampleStyleSheet()
    sub_style = ParagraphStyle(
        "SubText",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#475569"),
        leading=11,
    )
    section_style = ParagraphStyle(
        "SectionHdr",
        parent=styles["Heading3"],
        fontSize=9.5,
        textColor=colors.HexColor("#1e1b4b"),
        spaceBefore=6,
        spaceAfter=3,
    )
    cell_style = ParagraphStyle(
        "CellText",
        parent=styles["Normal"],
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor("#0f172a"),
    )

    issue_date = (created_at or datetime.now().isoformat())[:10]
    elements = []

    # Header Table: Seller Info | Quote Metadata
    header_data = [
        [
            Paragraph(
                f"<b>{escape(SELLER_NAME)}</b><br/>"
                f"{escape(SELLER_ADDRESS)}<br/>"
                f"State Code: {escape(str(SELLER_STATE_CODE))} | Sample Demo GSTIN: {escape(SELLER_GSTIN)}",
                sub_style,
            ),
            Paragraph(
                f"<b>PROFORMA INVOICE</b><br/>"
                f"Quote ID: <b>{escape(quote.quote_id)}</b><br/>"
                f"Date: {escape(issue_date)}<br/>"
                f"Terms: <b>{escape(quote.payment_terms)}</b>",
                ParagraphStyle(
                    "RightMeta",
                    parent=sub_style,
                    alignment=2,
                ),
            ),
        ]
    ]
    header_table = Table(header_data, colWidths=[112 * mm, 70 * mm])
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, 0), 1.2, colors.HexColor("#4f46e5")),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 5 * mm))

    # Bill To Box
    bill_to = Table(
        [
            [
                Paragraph(
                    f"<b>Bill To: {escape(customer.company_name)}</b><br/>"
                    f"Attn: {escape(customer.contact_name)} ({escape(customer.phone)} | {escape(customer.email)})<br/>"
                    f"{escape(customer.city)}, {escape(customer.state_name)} (State Code: {escape(str(customer.state_code))})<br/>"
                    f"Demo GSTIN: {escape(customer.gstin)}",
                    sub_style,
                )
            ]
        ],
        colWidths=[182 * mm],
    )
    bill_to.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#cbd5e1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(bill_to)
    elements.append(Spacer(1, 4 * mm))

    # Approval Risk Banner (if applicable)
    if quote.approval_required and quote.approval_flags:
        flags_str = escape(" | ".join(quote.approval_flags))
        banner = Table(
            [
                [
                    Paragraph(
                        f"<b>GUARDRAIL / APPROVAL NOTICE:</b> {flags_str}",
                        ParagraphStyle(
                            "WarnText",
                            parent=sub_style,
                            textColor=colors.HexColor("#991b1b"),
                            fontSize=8,
                        ),
                    )
                ]
            ],
            colWidths=[182 * mm],
        )
        banner.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef2f2")),
                    ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#ef4444")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        elements.append(banner)
        elements.append(Spacer(1, 4 * mm))

    # Line Items Table
    elements.append(Paragraph("Line Items & Tax Breakdown", section_style))
    table_rows = [
        [
            "SKU",
            "Description",
            "HSN",
            "Qty",
            "Net Unit",
            "Disc%",
            "Subtotal",
            "GST%",
            "Tax",
            "Total",
        ]
    ]
    for item in quote.line_items:
        table_rows.append(
            [
                Paragraph(escape(item.sku), cell_style),
                Paragraph(escape(item.name), cell_style),
                item.hsn_code,
                str(item.qty),
                f"{item.net_unit_price:,.2f}",
                f"{item.discount_pct:.1f}%",
                f"{item.line_subtotal:,.2f}",
                f"{item.gst_rate_pct:.0f}%",
                f"{item.line_tax:,.2f}",
                f"{item.line_total:,.2f}",
            ]
        )

    col_widths = [
        23 * mm,
        42 * mm,
        13 * mm,
        11 * mm,
        18 * mm,
        12 * mm,
        19 * mm,
        11 * mm,
        15 * mm,
        18 * mm,
    ]
    items_table = Table(table_rows, colWidths=col_widths, repeatRows=1)
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e1b4b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 7.5),
                ("FONTSIZE", (0, 1), (-1, -1), 7.5),
                ("ALIGN", (3, 0), (-1, -1), "RIGHT"),
                ("ALIGN", (0, 0), (2, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(items_table)
    elements.append(Spacer(1, 5 * mm))

    # Generate QR Code PNG in memory
    qr = qrcode.QRCode(version=None, box_size=5, border=2)
    qr.add_data(quote.upi_uri)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#1e1b4b", back_color="white").convert("RGB")
    qr_buf = io.BytesIO()
    qr_img.save(qr_buf, format="PNG")
    qr_buf.seek(0)
    rl_qr = Image(qr_buf, width=32 * mm, height=32 * mm)

    # Left: UPI QR Box | Right: Totals Box
    qr_panel = Table(
        [
            [rl_qr],
            [
                Paragraph(
                    f"<b>Scan to Pay Advance: {_inr(quote.advance_amount)} via UPI</b><br/>"
                    f"Terms: {escape(quote.payment_terms)} ({int(quote.advance_pct * 100)}% Advance)",
                    ParagraphStyle("QrLbl", parent=sub_style, fontSize=7.5, alignment=1),
                )
            ],
        ],
        colWidths=[76 * mm],
    )
    qr_panel.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#4f46e5")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef2ff")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )

    tax_rows = [["Subtotal:", _inr(quote.subtotal)]]
    if quote.igst > 0:
        tax_rows.append(["IGST (Inter-State):", _inr(quote.igst)])
    else:
        tax_rows.append(["CGST (Intra-State):", _inr(quote.cgst)])
        tax_rows.append(["SGST (Intra-State):", _inr(quote.sgst)])
    tax_rows.append(["Grand Total:", _inr(quote.grand_total)])
    tax_rows.append([f"Advance Due ({int(quote.advance_pct * 100)}%):", _inr(quote.advance_amount)])

    totals_table = Table(tax_rows, colWidths=[54 * mm, 44 * mm])
    totals_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("FONTNAME", (0, -2), (-1, -1), "Helvetica-Bold"),
                ("LINEABOVE", (0, -2), (-1, -2), 0.8, colors.HexColor("#1e1b4b")),
                ("BACKGROUND", (0, -2), (-1, -2), colors.HexColor("#f1f5f9")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )

    bottom_grid = Table([[qr_panel, Spacer(1, 1), totals_table]], colWidths=[78 * mm, 4 * mm, 100 * mm])
    bottom_grid.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(bottom_grid)
    elements.append(Spacer(1, 6 * mm))

    # Internal Demo Footer Badge
    elements.append(
        Paragraph(
            f"<b>Internal Demo View:</b> Gross Margin = {quote.overall_margin_pct:.2f}% | "
            f"Generated by LeadPulse AI (Synthetic Demo Data — Ghanex Buildathon 2026)",
            ParagraphStyle(
                "FooterNote",
                parent=sub_style,
                fontSize=7.5,
                textColor=colors.HexColor("#64748b"),
                alignment=1,
            ),
        )
    )

    doc.build(elements)
    return pdf_path
