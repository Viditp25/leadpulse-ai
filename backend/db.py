from __future__ import annotations

import csv
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend.models import CatalogSKU, Customer, LineItemInput
from backend.pdf_generator import generate_proforma_pdf
from backend.pricing_engine import calculate_quote

BASE_DIR = Path(__file__).resolve().parent
SEED_DIR = BASE_DIR / "seed_data"
DEFAULT_DB_PATH = BASE_DIR / "leadpulse.db"


def get_db_path() -> Path:
    env_path = os.getenv("DATABASE_PATH", "").strip()
    if env_path:
        p = Path(env_path)
        return p if p.is_absolute() else BASE_DIR.parent / p
    return DEFAULT_DB_PATH


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS customers (
            id TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            contact_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT NOT NULL,
            city TEXT NOT NULL,
            state_name TEXT NOT NULL,
            state_code TEXT NOT NULL,
            gstin TEXT NOT NULL,
            preferred_lang TEXT NOT NULL,
            credit_limit REAL NOT NULL,
            current_unpaid_balance REAL NOT NULL,
            has_overdue_60_plus INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS catalog_skus (
            sku TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            unit TEXT NOT NULL,
            hsn_code TEXT NOT NULL,
            cost_price REAL NOT NULL,
            list_price REAL NOT NULL,
            min_margin_pct REAL NOT NULL,
            moq INTEGER NOT NULL,
            gst_rate_pct REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS leads (
            id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            raw_message TEXT NOT NULL,
            channel TEXT NOT NULL,
            detected_lang TEXT NOT NULL,
            extracted_json TEXT NOT NULL,
            missing_fields_json TEXT NOT NULL,
            reply_draft TEXT NOT NULL,
            call_script_json TEXT NOT NULL,
            extraction_mode TEXT NOT NULL,
            stage TEXT NOT NULL,
            created_at TEXT NOT NULL,
            sla_deadline TEXT NOT NULL,
            urgency TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(id)
        );

        CREATE TABLE IF NOT EXISTS quotes (
            id TEXT PRIMARY KEY,
            lead_id TEXT NOT NULL,
            customer_id TEXT NOT NULL,
            line_items_json TEXT NOT NULL,
            subtotal REAL NOT NULL,
            cgst REAL NOT NULL,
            sgst REAL NOT NULL,
            igst REAL NOT NULL,
            grand_total REAL NOT NULL,
            overall_margin_pct REAL NOT NULL,
            payment_terms TEXT NOT NULL,
            advance_pct REAL NOT NULL,
            advance_amount REAL NOT NULL,
            approval_required INTEGER NOT NULL,
            approval_approved INTEGER NOT NULL,
            approval_flags_json TEXT NOT NULL,
            upi_uri TEXT NOT NULL,
            pdf_filename TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (lead_id) REFERENCES leads(id),
            FOREIGN KEY (customer_id) REFERENCES customers(id)
        );

        CREATE TABLE IF NOT EXISTS invoices (
            id TEXT PRIMARY KEY,
            quote_id TEXT NOT NULL,
            customer_id TEXT NOT NULL,
            amount_due REAL NOT NULL,
            issued_date TEXT NOT NULL,
            due_date TEXT NOT NULL,
            paid_at TEXT,
            status TEXT NOT NULL,
            FOREIGN KEY (quote_id) REFERENCES quotes(id),
            FOREIGN KEY (customer_id) REFERENCES customers(id)
        );
        """
    )
    conn.commit()


def seed_database(conn: sqlite3.Connection) -> None:
    """Idempotent seed loader for catalog, customers, 5 leads, quotes, and 6 invoices."""
    # 1. Seed catalog_skus
    existing_skus = conn.execute("SELECT COUNT(*) FROM catalog_skus").fetchone()[0]
    if existing_skus == 0:
        with open(SEED_DIR / "catalog.csv", "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                conn.execute(
                    """
                    INSERT INTO catalog_skus (
                        sku, name, category, unit, hsn_code,
                        cost_price, list_price, min_margin_pct, moq, gst_rate_pct
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["sku"],
                        row["name"],
                        row["category"],
                        row["unit"],
                        row["hsn_code"],
                        float(row["cost_price"]),
                        float(row["list_price"]),
                        float(row["min_margin_pct"]),
                        int(row["moq"]),
                        float(row["gst_rate_pct"]),
                    ),
                )

    # 2. Seed customers
    existing_custs = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    if existing_custs == 0:
        with open(SEED_DIR / "customers.json", "r", encoding="utf-8") as f:
            customers_data = json.load(f)
            for c in customers_data:
                conn.execute(
                    """
                    INSERT INTO customers (
                        id, company_name, contact_name, phone, email, city,
                        state_name, state_code, gstin, preferred_lang,
                        credit_limit, current_unpaid_balance, has_overdue_60_plus
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        c["id"],
                        c["company_name"],
                        c["contact_name"],
                        c["phone"],
                        c["email"],
                        c["city"],
                        c["state_name"],
                        c["state_code"],
                        c["gstin"],
                        c["preferred_lang"],
                        float(c["credit_limit"]),
                        float(c["current_unpaid_balance"]),
                        int(c["has_overdue_60_plus"]),
                    ),
                )

    conn.commit()

    # Load lookup maps for quote seeding
    catalog_rows = conn.execute("SELECT * FROM catalog_skus").fetchall()
    catalog_by_sku = {r["sku"]: CatalogSKU(**dict(r)) for r in catalog_rows}
    cust_rows = conn.execute("SELECT * FROM customers").fetchall()
    cust_by_id = {r["id"]: Customer(**dict(r)) for r in cust_rows}

    # 3. Seed 5 leads across stages (new, qualified, quote_sent, invoiced, paid)
    existing_leads = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    now = datetime.now(timezone.utc)

    if existing_leads == 0:
        seed_leads: list[dict[str, Any]] = [
            {
                "id": "LEAD-101",
                "customer_id": "CUST-01",
                "raw_message": "Hi team, please share Proforma Invoice for 500 x BOX-5PLY-M for our Chakan Pune plant. Need delivery this week.",
                "channel": "email",
                "detected_lang": "en",
                "lines": [{"sku": "BOX-5PLY-M", "qty": 500, "discount_pct": 0.0}],
                "missing_fields": [],
                "reply_draft": "Dear Mahesh Kulkarni (Mahesh Industrial Group),\nThank you for your enquiry for 500 pcs of BOX-5PLY-M. Our team has prepared your GST-compliant Proforma Invoice (CGST+SGST) for immediate review.",
                "call_script": [
                    "Acknowledge receipt within 15-min SLA for 500 pcs BOX-5PLY-M.",
                    "Confirm Chakan Pune delivery slot and standard 12% GST (CGST+SGST).",
                    "Share Proforma Invoice PDF with 30% UPI advance QR.",
                ],
                "stage": "quote_sent",
                "urgency": "medium",
                "offset_min": -4,
                "quote_id": "QT-2026-101",
                "approved": 1,
            },
            {
                "id": "LEAD-102",
                "customer_id": "CUST-02",
                "raw_message": "Namaste bhai, humein 100 rolls STR-FILM-500 chahiye Ahmedabad ke liye. 12% discount milega kya? Jaldi bhejo.",
                "channel": "whatsapp",
                "detected_lang": "hi",
                "lines": [{"sku": "STR-FILM-500", "qty": 100, "discount_pct": 12.0}],
                "missing_fields": [],
                "reply_draft": "Namaste Rajesh Patel ji (Sakha Global EXIM),\nAapki enquiry (100 rolls STR-FILM-500, 12% discount request) ke liye dhanyavaad! Humne IGST quote generate kiya hai aur manager approval process mein hai.",
                "call_script": [
                    "Greet Rajesh ji in Hinglish and confirm 15-min SLA response for 100 rolls STR-FILM-500.",
                    "Explain 12% discount drops gross margin below 15% floor — offer 6% max or volume bundle.",
                    "Confirm Gujarat IGST (18%) and share UPI advance QR upon approval.",
                ],
                "stage": "qualified",
                "urgency": "high",
                "offset_min": -6,
                "quote_id": "QT-2026-102",
                "approved": 0,
            },
            {
                "id": "LEAD-103",
                "customer_id": "CUST-03",
                "raw_message": "Namaskar, aamchya Nashik export packing sathi corrugated boxes pahijet. Krupaya rate lavkar pathva.",
                "channel": "whatsapp",
                "detected_lang": "mr",
                "lines": [{"sku": "BOX-5PLY-M", "qty": 150, "discount_pct": 0.0}],
                "missing_fields": ["exact_quantity", "dimensions_or_ply_spec"],
                "reply_draft": "Namaskar Sandeep Deshmukh (Deccan Agro Exports),\nTumchya enquiry baddal dhanyavaad! Proforma Invoice final karnyapurvi krupaya box che ply (3/5/7-ply), dimensions ani nakki quantity confirm kara.",
                "call_script": [
                    "Greet Sandeep in Marathi and confirm rapid 15-min SLA callback.",
                    "Ask for missing box ply/dimensions and exact quantity.",
                    "Politely inform about 100% Advance policy due to 60+ day overdue balance.",
                ],
                "stage": "new",
                "urgency": "high",
                "offset_min": -2,
                "quote_id": "QT-2026-103",
                "approved": 0,
            },
            {
                "id": "LEAD-104",
                "customer_id": "CUST-04",
                "raw_message": "Please invoice our approved order for 400 x BOPP-TAPE-48 and 100 x BUB-WRAP-1M for Bengaluru warehouse.",
                "channel": "email",
                "detected_lang": "en",
                "lines": [
                    {"sku": "BOPP-TAPE-48", "qty": 400, "discount_pct": 2.0},
                    {"sku": "BUB-WRAP-1M", "qty": 100, "discount_pct": 0.0},
                ],
                "missing_fields": [],
                "reply_draft": "Dear Ananya Rao (Apex Food Products),\nThank you for your confirmation. Your Proforma Invoice and Tax Invoice for Bengaluru dispatch are ready.",
                "call_script": [
                    "Confirm Bengaluru dispatch timeline with Ananya Rao.",
                    "Verify IGST (18%) and Net-30 terms.",
                    "Share UPI advance link for immediate dispatch release.",
                ],
                "stage": "invoiced",
                "urgency": "low",
                "offset_min": -12,
                "quote_id": "QT-2026-104",
                "approved": 1,
            },
            {
                "id": "LEAD-105",
                "customer_id": "CUST-01",
                "raw_message": "Repeat order: 60 x WOOD-PAL-STD for Pune assembly line. Same terms as last month.",
                "channel": "web",
                "detected_lang": "en",
                "lines": [{"sku": "WOOD-PAL-STD", "qty": 60, "discount_pct": 0.0}],
                "missing_fields": [],
                "reply_draft": "Dear Mahesh Kulkarni,\nThank you for your repeat order of 60 x WOOD-PAL-STD. Payment received and dispatch completed!",
                "call_script": [
                    "Thank Mahesh Industrial Group for repeat pallet order.",
                    "Confirm ISPM-15 heat-treatment certificate enclosed.",
                    "Mark invoice paid and schedule next monthly check-in.",
                ],
                "stage": "paid",
                "urgency": "low",
                "offset_min": -18,
                "quote_id": "QT-2026-105",
                "approved": 1,
            },
        ]

        for sl in seed_leads:
            created = now + timedelta(minutes=sl["offset_min"])
            sla = created + timedelta(minutes=15)
            conn.execute(
                """
                INSERT INTO leads (
                    id, customer_id, raw_message, channel, detected_lang,
                    extracted_json, missing_fields_json, reply_draft,
                    call_script_json, extraction_mode, stage, created_at, sla_deadline, urgency
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sl["id"],
                    sl["customer_id"],
                    sl["raw_message"],
                    sl["channel"],
                    sl["detected_lang"],
                    json.dumps(sl["lines"]),
                    json.dumps(sl["missing_fields"]),
                    sl["reply_draft"],
                    json.dumps(sl["call_script"]),
                    "rule_fallback",
                    sl["stage"],
                    created.isoformat(),
                    sla.isoformat(),
                    sl["urgency"],
                ),
            )

            cust = cust_by_id[sl["customer_id"]]
            line_inputs = [LineItemInput(**li) for li in sl["lines"]]
            q_res = calculate_quote(sl["quote_id"], cust, line_inputs, catalog_by_sku)
            pdf_path = generate_proforma_pdf(q_res, cust, created.isoformat())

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
                    sl["id"],
                    sl["customer_id"],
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
                    sl["approved"],
                    json.dumps(q_res.approval_flags),
                    q_res.upi_uri,
                    pdf_path.name,
                    created.isoformat(),
                ),
            )

    # 4. Seed 6 invoices across 0-30, 31-60, 60+ overdue buckets + paid
    existing_invoices = conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
    if existing_invoices == 0:
        today = now.date()
        seed_invoices = [
            # 0-30 days bucket (issued 10 days ago, due in 20 days -> pending)
            ("INV-2026-001", "QT-2026-104", "CUST-04", 45000.0, (today - timedelta(days=10)).isoformat(), (today + timedelta(days=20)).isoformat(), None, "pending"),
            # 0-30 days bucket (issued 22 days ago, due in 8 days -> pending)
            ("INV-2026-002", "QT-2026-101", "CUST-01", 80000.0, (today - timedelta(days=22)).isoformat(), (today + timedelta(days=8)).isoformat(), None, "pending"),
            # 31-60 days bucket (issued 42 days ago, due 12 days ago -> overdue)
            ("INV-2026-003", "QT-2026-102", "CUST-02", 110000.0, (today - timedelta(days=42)).isoformat(), (today - timedelta(days=12)).isoformat(), None, "overdue"),
            # 60+ days overdue (issued 48 days ago -> 31-60d bucket)
            ("INV-2026-004", "QT-2026-103", "CUST-03", 55000.0, (today - timedelta(days=48)).isoformat(), (today - timedelta(days=18)).isoformat(), None, "overdue"),
            # 60+ days overdue (issued 78 days ago -> 60+d bucket)
            ("INV-2026-005", "QT-2026-103", "CUST-03", 85000.0, (today - timedelta(days=78)).isoformat(), (today - timedelta(days=48)).isoformat(), None, "overdue"),
            # Paid invoice
            ("INV-2026-006", "QT-2026-105", "CUST-01", 59808.0, (today - timedelta(days=18)).isoformat(), (today + timedelta(days=12)).isoformat(), (today - timedelta(days=5)).isoformat(), "paid"),
        ]
        for inv in seed_invoices:
            conn.execute(
                """
                INSERT INTO invoices (id, quote_id, customer_id, amount_due, issued_date, due_date, paid_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                inv,
            )

    conn.commit()
