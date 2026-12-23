from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.db import get_connection, init_schema, seed_database
from backend.llm_service import extract_lead_intelligence, is_llm_configured
from backend.models import (
    CatalogSKU,
    Customer,
    HealthResponse,
    LeadIngestRequest,
    LeadStageUpdate,
    QuoteGenerateRequest,
)
from backend.pdf_generator import PDF_DIR, generate_proforma_pdf
from backend.pricing_engine import calculate_quote

load_dotenv()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    conn = get_connection()
    try:
        init_schema(conn)
        seed_database(conn)
    finally:
        conn.close()
    yield


app = FastAPI(
    title="LeadPulse AI API",
    description="Multilingual Quote-to-Cash CRM & ERP Copilot for Indian SMEs & Manufacturers",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/pdfs", StaticFiles(directory=str(PDF_DIR)), name="pdfs")


def _load_catalog(conn) -> dict[str, CatalogSKU]:
    rows = conn.execute("SELECT * FROM catalog_skus ORDER BY sku").fetchall()
    return {r["sku"]: CatalogSKU(**dict(r)) for r in rows}


def _load_customer(conn, customer_id: str) -> Customer:
    row = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Customer '{customer_id}' not found")
    return Customer(**dict(row))


def _format_quote_row(row) -> dict[str, Any]:
    d = dict(row)
    d["line_items"] = json.loads(d.pop("line_items_json"))
    d["approval_flags"] = json.loads(d.pop("approval_flags_json"))
    d["approval_required"] = bool(d["approval_required"])
    d["approval_approved"] = bool(d["approval_approved"])
    d["pdf_url"] = f"/api/quotes/{d['id']}/pdf"
    return d


def _format_lead_row(conn, row) -> dict[str, Any]:
    d = dict(row)
    d["extracted_lines"] = json.loads(d.pop("extracted_json"))
    d["missing_fields"] = json.loads(d.pop("missing_fields_json"))
    d["call_script"] = json.loads(d.pop("call_script_json"))

    # Compute SLA remaining seconds
    try:
        sla_dt = datetime.fromisoformat(d["sla_deadline"])
        if sla_dt.tzinfo is None:
            sla_dt = sla_dt.replace(tzinfo=timezone.utc)
        rem = int((sla_dt - datetime.now(timezone.utc)).total_seconds())
    except Exception:
        rem = 0
    d["sla_remaining_seconds"] = rem

    cust_row = conn.execute("SELECT * FROM customers WHERE id = ?", (d["customer_id"],)).fetchone()
    d["customer"] = dict(cust_row) if cust_row else None

    quote_row = conn.execute(
        "SELECT * FROM quotes WHERE lead_id = ? ORDER BY created_at DESC LIMIT 1",
        (d["id"],),
    ).fetchone()
    d["latest_quote"] = _format_quote_row(quote_row) if quote_row else None
    return d


def _build_payment_reminder(inv: dict[str, Any]) -> dict[str, str]:
    company = inv["company_name"]
    contact = inv["contact_name"]
    inv_id = inv["id"]
    amount = f"INR {inv['amount_due']:,.2f}"
    due = inv["due_date"]
    return {
        "en": (
            f"Dear {contact} ({company}), gentle reminder that Invoice {inv_id} for {amount} "
            f"was due on {due}. Kindly arrange payment via NEFT/UPI at the earliest so we can keep your dispatch priority active."
        ),
        "hi": (
            f"Namaste {contact} ji ({company}), aapko yaad dilana tha ki Invoice {inv_id} ({amount}) "
            f"ki due date {due} thi. Kripya jaldi UPI/NEFT se payment clear karein taaki aapke naye orders bina rukawat dispatch ho sakein."
        ),
        "mr": (
            f"Namaskar {contact} ({company}), Invoice {inv_id} ({amount}) chi due date {due} hoti. "
            f"Krupaya lakarat lakar UPI/NEFT dware payment purna karave, jyamule tumche pudhil dispatch velesir hotil."
        ),
    }


@app.get("/api/health", response_model=HealthResponse)
def health_check():
    conn = get_connection()
    try:
        counts = {
            "customers": conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0],
            "catalog_skus": conn.execute("SELECT COUNT(*) FROM catalog_skus").fetchone()[0],
            "leads": conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0],
            "quotes": conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0],
            "invoices": conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0],
        }
        return HealthResponse(
            status="ok",
            llm_configured=is_llm_configured(),
            db_counts=counts,
        )
    finally:
        conn.close()


@app.get("/api/catalog")
def list_catalog():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM catalog_skus ORDER BY sku").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/api/customers")
def list_customers():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM customers ORDER BY id").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/api/leads")
def list_leads():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM leads ORDER BY created_at DESC").fetchall()
        return [_format_lead_row(conn, r) for r in rows]
    finally:
        conn.close()


@app.post("/api/leads/ingest")
def ingest_lead(payload: LeadIngestRequest):
    conn = get_connection()
    try:
        customer = _load_customer(conn, payload.customer_id)
        catalog = _load_catalog(conn)

        extracted = extract_lead_intelligence(payload.raw_message, customer, catalog)
        now = datetime.now(timezone.utc)
        sla = now + timedelta(minutes=15)
        lead_id = f"LEAD-{uuid.uuid4().hex[:6].upper()}"

        stage = "qualified" if extracted.requested_lines and not extracted.missing_fields else "new"

        conn.execute(
            """
            INSERT INTO leads (
                id, customer_id, raw_message, channel, detected_lang,
                extracted_json, missing_fields_json, reply_draft,
                call_script_json, extraction_mode, stage, created_at, sla_deadline, urgency
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                customer.id,
                payload.raw_message,
                payload.channel,
                extracted.detected_lang,
                json.dumps([li.model_dump() for li in extracted.requested_lines]),
                json.dumps(extracted.missing_fields),
                extracted.reply_draft,
                json.dumps(extracted.call_script),
                extracted.extraction_mode,
                stage,
                now.isoformat(),
                sla.isoformat(),
                extracted.urgency,
            ),
        )

        # Auto-create initial draft quote if line items were extracted
        if extracted.requested_lines:
            quote_id = f"QT-{now.year}-{uuid.uuid4().hex[:5].upper()}"
            q_res = calculate_quote(quote_id, customer, extracted.requested_lines, catalog)
            pdf_path = generate_proforma_pdf(q_res, customer, now.isoformat())
            conn.execute(
                """
                INSERT INTO quotes (
                    id, lead_id, customer_id, line_items_json, subtotal, cgst, sgst, igst,
                    grand_total, overall_margin_pct, payment_terms, advance_pct, advance_amount,
                    approval_required, approval_approved, approval_flags_json, upi_uri,
                    pdf_filename, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    q_res.quote_id,
                    lead_id,
                    customer.id,
                    json.dumps([li.model_dump() for li in q_res.line_items]),
                    q_res.subtotal,
                    q_res.cgst,
                    q_res.sgst,
                    q_res.igst,
                    q_res.grand_total,
                    q_res.overall_margin_pct,
                    q_res.payment_terms,
                    q_res.advance_pct,
                    q_res.advance_amount,
                    1 if q_res.approval_required else 0,
                    0 if q_res.approval_required else 1,
                    json.dumps(q_res.approval_flags),
                    q_res.upi_uri,
                    pdf_path.name,
                    now.isoformat(),
                ),
            )

        conn.commit()
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return _format_lead_row(conn, row)
    finally:
        conn.close()


@app.patch("/api/leads/{lead_id}/stage")
def update_lead_stage(lead_id: str, body: LeadStageUpdate):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Lead '{lead_id}' not found")
        conn.execute("UPDATE leads SET stage = ? WHERE id = ?", (body.stage, lead_id))
        conn.commit()
        updated = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return _format_lead_row(conn, updated)
    finally:
        conn.close()


@app.post("/api/quotes/generate")
def generate_quote(payload: QuoteGenerateRequest):
    conn = get_connection()
    try:
        lead_row = conn.execute("SELECT * FROM leads WHERE id = ?", (payload.lead_id,)).fetchone()
        if not lead_row:
            raise HTTPException(status_code=404, detail=f"Lead '{payload.lead_id}' not found")

        customer = _load_customer(conn, payload.customer_id)
        catalog = _load_catalog(conn)
        now = datetime.now(timezone.utc)
        quote_id = f"QT-{now.year}-{uuid.uuid4().hex[:5].upper()}"

        q_res = calculate_quote(quote_id, customer, payload.lines, catalog)
        pdf_path = generate_proforma_pdf(q_res, customer, now.isoformat())

        conn.execute(
            """
            INSERT INTO quotes (
                id, lead_id, customer_id, line_items_json, subtotal, cgst, sgst, igst,
                grand_total, overall_margin_pct, payment_terms, advance_pct, advance_amount,
                approval_required, approval_approved, approval_flags_json, upi_uri,
                pdf_filename, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                q_res.quote_id,
                payload.lead_id,
                customer.id,
                json.dumps([li.model_dump() for li in q_res.line_items]),
                q_res.subtotal,
                q_res.cgst,
                q_res.sgst,
                q_res.igst,
                q_res.grand_total,
                q_res.overall_margin_pct,
                q_res.payment_terms,
                q_res.advance_pct,
                q_res.advance_amount,
                1 if q_res.approval_required else 0,
                0 if q_res.approval_required else 1,
                json.dumps(q_res.approval_flags),
                q_res.upi_uri,
                pdf_path.name,
                now.isoformat(),
            ),
        )

        # Update lead extracted lines and stage if still new
        new_stage = lead_row["stage"]
        if new_stage == "new":
            new_stage = "qualified"
        conn.execute(
            "UPDATE leads SET extracted_json = ?, stage = ? WHERE id = ?",
            (json.dumps([li.model_dump() for li in payload.lines]), new_stage, payload.lead_id),
        )
        conn.commit()

        q_row = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
        return _format_quote_row(q_row)
    finally:
        conn.close()


@app.post("/api/quotes/{quote_id}/approve")
def approve_quote(quote_id: str):
    conn = get_connection()
    try:
        q_row = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
        if not q_row:
            raise HTTPException(status_code=404, detail=f"Quote '{quote_id}' not found")
        conn.execute("UPDATE quotes SET approval_approved = 1 WHERE id = ?", (quote_id,))
        conn.execute("UPDATE leads SET stage = 'quote_sent' WHERE id = ?", (q_row["lead_id"],))
        conn.commit()
        updated = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
        return _format_quote_row(updated)
    finally:
        conn.close()


@app.post("/api/quotes/{quote_id}/convert-invoice")
def convert_quote_to_invoice(quote_id: str):
    conn = get_connection()
    try:
        q_row = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
        if not q_row:
            raise HTTPException(status_code=404, detail=f"Quote '{quote_id}' not found")

        if q_row["approval_required"] and not q_row["approval_approved"]:
            raise HTTPException(
                status_code=400,
                detail="Quote requires manager approval before converting to invoice.",
            )

        existing_inv = conn.execute("SELECT * FROM invoices WHERE quote_id = ?", (quote_id,)).fetchone()
        if existing_inv:
            return dict(existing_inv)

        inv_id = f"INV-{datetime.now(timezone.utc).year}-{uuid.uuid4().hex[:5].upper()}"
        today = date.today()
        due_days = 0 if "Advance" in q_row["payment_terms"] and q_row["advance_pct"] == 1.0 else 30
        due_date = today + timedelta(days=due_days)

        conn.execute(
            """
            INSERT INTO invoices (id, quote_id, customer_id, amount_due, issued_date, due_date, paid_at, status)
            VALUES (?, ?, ?, ?, ?, ?, NULL, 'pending')
            """,
            (
                inv_id,
                quote_id,
                q_row["customer_id"],
                q_row["grand_total"],
                today.isoformat(),
                due_date.isoformat(),
            ),
        )
        conn.execute(
            "UPDATE customers SET current_unpaid_balance = ROUND(current_unpaid_balance + ?, 2) WHERE id = ?",
            (q_row["grand_total"], q_row["customer_id"]),
        )
        conn.execute("UPDATE leads SET stage = 'invoiced' WHERE id = ?", (q_row["lead_id"],))
        conn.commit()

        inv_row = conn.execute("SELECT * FROM invoices WHERE id = ?", (inv_id,)).fetchone()
        return dict(inv_row)
    finally:
        conn.close()


@app.get("/api/quotes/{quote_id}/pdf")
def get_quote_pdf(quote_id: str):
    pdf_path = PDF_DIR / f"{quote_id}.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail=f"PDF for quote '{quote_id}' not found")
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{quote_id}.pdf"'},
    )


@app.get("/api/invoices")
def list_invoices():
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT i.*, c.company_name, c.contact_name, c.preferred_lang, c.city
            FROM invoices i
            JOIN customers c ON i.customer_id = c.id
            ORDER BY i.issued_date DESC
            """
        ).fetchall()
        today = date.today()
        result = []
        for r in rows:
            d = dict(r)
            issued = date.fromisoformat(d["issued_date"])
            d["age_days"] = (today - issued).days
            d["reminders"] = _build_payment_reminder(d)
            result.append(d)
        return result
    finally:
        conn.close()


@app.post("/api/invoices/{invoice_id}/mark-paid")
def mark_invoice_paid(invoice_id: str):
    conn = get_connection()
    try:
        inv = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
        if not inv:
            raise HTTPException(status_code=404, detail=f"Invoice '{invoice_id}' not found")
        if inv["status"] == "paid":
            return dict(inv)

        paid_at = date.today().isoformat()
        conn.execute(
            "UPDATE invoices SET status = 'paid', paid_at = ? WHERE id = ?",
            (paid_at, invoice_id),
        )
        conn.execute(
            "UPDATE customers SET current_unpaid_balance = MAX(0.0, ROUND(current_unpaid_balance - ?, 2)) WHERE id = ?",
            (inv["amount_due"], inv["customer_id"]),
        )

        # Move linked lead to paid
        q_row = conn.execute("SELECT lead_id FROM quotes WHERE id = ?", (inv["quote_id"],)).fetchone()
        if q_row:
            conn.execute("UPDATE leads SET stage = 'paid' WHERE id = ?", (q_row["lead_id"],))

        conn.commit()
        updated = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
        return dict(updated)
    finally:
        conn.close()


@app.get("/api/finance/summary")
def finance_summary():
    conn = get_connection()
    try:
        today = date.today()
        inv_rows = conn.execute(
            """
            SELECT i.*, c.company_name, c.contact_name, c.preferred_lang
            FROM invoices i
            JOIN customers c ON i.customer_id = c.id
            """
        ).fetchall()

        bucket_0_30 = 0.0
        bucket_31_60 = 0.0
        bucket_60_plus = 0.0
        total_unpaid = 0.0
        total_age_weighted = 0.0
        overdue_reminders: list[dict[str, Any]] = []

        for r in inv_rows:
            d = dict(r)
            if d["status"] == "paid":
                continue
            amt = float(d["amount_due"])
            issued = date.fromisoformat(d["issued_date"])
            age_days = max(0, (today - issued).days)
            total_unpaid = round(total_unpaid + amt, 2)
            total_age_weighted += amt * age_days

            if age_days <= 30:
                bucket_0_30 = round(bucket_0_30 + amt, 2)
            elif age_days <= 60:
                bucket_31_60 = round(bucket_31_60 + amt, 2)
            else:
                bucket_60_plus = round(bucket_60_plus + amt, 2)

            if d["status"] == "overdue" or age_days > 30:
                overdue_reminders.append(
                    {
                        "invoice_id": d["id"],
                        "customer_id": d["customer_id"],
                        "company_name": d["company_name"],
                        "preferred_lang": d["preferred_lang"],
                        "amount_due": amt,
                        "age_days": age_days,
                        "due_date": d["due_date"],
                        "reminders": _build_payment_reminder(d),
                    }
                )

        dso_estimate = round(total_age_weighted / total_unpaid, 1) if total_unpaid > 0 else 0.0

        # Pipeline weighted 30-day expected cash inflow:
        # quote_sent * 0.50 + invoiced * 0.90 - overdue_60_plus_risk
        quote_sent_total = (
            conn.execute(
                """
                SELECT COALESCE(SUM(q.grand_total), 0.0)
                FROM quotes q
                JOIN leads l ON q.lead_id = l.id
                WHERE l.stage = 'quote_sent'
                AND q.id = (SELECT q2.id FROM quotes q2 WHERE q2.lead_id = l.id ORDER BY q2.created_at DESC LIMIT 1)
                """
            ).fetchone()[0]
            or 0.0
        )
        invoiced_total = (
            conn.execute(
                """
                SELECT COALESCE(SUM(q.grand_total), 0.0)
                FROM quotes q
                JOIN leads l ON q.lead_id = l.id
                WHERE l.stage = 'invoiced'
                AND q.id = (SELECT q2.id FROM quotes q2 WHERE q2.lead_id = l.id ORDER BY q2.created_at DESC LIMIT 1)
                """
            ).fetchone()[0]
            or 0.0
        )

        weighted_cash_inflow = round(
            (float(quote_sent_total) * 0.50) + (float(invoiced_total) * 0.90) - bucket_60_plus,
            2,
        )

        return {
            "total_unpaid_ar": total_unpaid,
            "bucket_0_30": bucket_0_30,
            "bucket_31_60": bucket_31_60,
            "bucket_60_plus": bucket_60_plus,
            "dso_estimate_days": dso_estimate,
            "weighted_30d_cash_inflow": weighted_cash_inflow,
            "overdue_reminders": overdue_reminders,
        }
    finally:
        conn.close()
