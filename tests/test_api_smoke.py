from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app


def test_api_end_to_end_smoke(tmp_path, monkeypatch):
    # Isolate smoke test to a temporary SQLite DB so backend/leadpulse.db is untouched
    test_db = tmp_path / "test_leadpulse.db"
    monkeypatch.setenv("DATABASE_PATH", str(test_db))

    with TestClient(app) as client:
        # 1. Health
        h = client.get("/api/health")
        assert h.status_code == 200
        h_data = h.json()
        assert h_data["status"] == "ok"
        assert h_data["db_counts"]["catalog_skus"] >= 18
        assert h_data["db_counts"]["customers"] >= 4

        # 2. Leads & Finance Summary
        leads_res = client.get("/api/leads")
        assert leads_res.status_code == 200
        assert len(leads_res.json()) >= 5

        fin_res = client.get("/api/finance/summary")
        assert fin_res.status_code == 200
        fin = fin_res.json()
        assert fin["total_unpaid_ar"] > 0
        assert fin["bucket_60_plus"] > 0
        assert fin["weighted_30d_cash_inflow"] > 0

        # 3. Ingest Multilingual Lead (Hinglish + discount)
        ingest_res = client.post(
            "/api/leads/ingest",
            json={
                "customer_id": "CUST-02",
                "raw_message": "Namaste bhai, 100 rolls STR-FILM-500 chahiye 12% discount par urgent",
                "channel": "whatsapp",
            },
        )
        assert ingest_res.status_code == 200
        lead = ingest_res.json()
        assert lead["detected_lang"] == "hi"
        assert lead["extraction_mode"] in ("llm", "rule_fallback")
        assert lead["extracted_lines"][0]["qty"] == 100

        # 4. Generate Quote + PDF
        quote_res = client.post(
            "/api/quotes/generate",
            json={
                "lead_id": lead["id"],
                "customer_id": "CUST-02",
                "lines": [{"sku": "STR-FILM-500", "qty": 100, "discount_pct": 12.0}],
            },
        )
        assert quote_res.status_code == 200
        quote = quote_res.json()
        assert quote["igst"] > 0
        assert quote["cgst"] == 0.0
        assert quote["approval_required"] is True

        pdf_http = client.get(quote["pdf_url"])
        assert pdf_http.status_code == 200
        assert pdf_http.headers["content-type"] == "application/pdf"
        assert len(pdf_http.content) > 1000
