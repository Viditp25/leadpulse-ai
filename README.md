# LeadPulse AI

**Selected Track:** Track 2 — Software Development & Business Automation *(Ghanex End-Of-Year Buildathon 2026)*  
**Tagline:** Multilingual Quote-to-Cash CRM & ERP Copilot for Indian SMEs & Manufacturers.

---

## Demo Walkthrough
Watch the 1080p narrated walkthrough video: [demo/leadpulse_ai_demo.mp4](demo/leadpulse_ai_demo.mp4)
Youtube link:https://youtu.be/aqXDZi7qtMM

Scenarios demonstrated in the video:
1. **Hinglish Discount + IGST Guardrail (`CUST-02`, Ahmedabad):** Extracts `100 rolls STR-FILM-500` at `12%` discount, computes inter-state `IGST (18%)`, flags `LOW_MARGIN` (`11.87% < 15%` floor), previews A4 Proforma PDF + UPI QR, and unlocks via Manager Approval → Tax Invoice.
2. **Marathi Overdue + Missing Spec (`CUST-03`, Nashik):** Highlights missing box dimensions/quantity, enforces `100% Advance` due to `OVERDUE_60_PLUS`, and demonstrates 1-click EN / HI / MR WhatsApp payment reminders in the Receivables Ledger.
3. **Live Pipeline & Finance Sync:** Real-time AR aging buckets (`0–30d`, `31–60d`, `60+d`), weighted 30-day cash inflow forecast, and instant dashboard refresh.

---

## 1. Problem Statement
Indian SMEs, exporters, and industrial manufacturers receive unstructured enquiries every day over WhatsApp, email, and web forms in **English, Hindi/Hinglish, and Marathi**. Sales and finance teams face three recurring bottlenecks:
1. **Missed 15-minute response SLAs** due to manual SKU lookup and translation delays.
2. **Margin leakage** from unapproved ad-hoc discounts and below-MOQ orders.
3. **Working-capital crunches** caused by quoting customers who have exceeded credit limits or carry 60+ day overdue invoices, plus slow follow-ups on receivables.

---

## 2. Proposed Solution & Key Features
**LeadPulse AI** unifies multilingual enquiry intake, deterministic GST/margin/credit guardrails, Proforma Invoice PDF + UPI QR generation, and AR aging follow-ups in one zero-flake workspace:
- **Dual-Mode Multilingual Ingest (`EN / HI / MR`)**: Supports any OpenAI-compatible or local Ollama endpoint via `.env` (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`), with a built-in deterministic `rule_fallback` engine so the app runs **100% offline** with zero API keys.
- **15-Minute Live SLA Kanban**: Tracks leads across `New Lead → Qualified → Quote Sent → Invoiced → Paid` with live countdown badges.
- **Deterministic Pricing, GST & Credit Engine (`pricing_engine.py`)**: Never delegates arithmetic to an LLM. Computes intra-state `CGST + SGST` vs inter-state `IGST`, gross margin floor checks (`15%`), MOQ checks, and automatic payment term shifts (`50% Advance` on credit limit exceedance, `100% Advance` on 60+ day overdue accounts).
- **Proforma Invoice PDF + Embedded UPI QR (`pdf_generator.py`)**: Generates A4 PDFs with HSN codes, tax split, guardrail notices, and a scannable `upi://pay` advance QR code.
- **Receivables & Cash Inflow Strip**: Real-time `0–30d`, `31–60d`, and `60+d` AR aging buckets, DSO estimate, weighted 30-day cash inflow forecast, and 1-click EN/HI/MR WhatsApp payment reminders.

---

## 3. Tech Stack & Architecture
- **Backend:** Python 3.11+, FastAPI, Uvicorn, SQLite (`sqlite3`), Pydantic v2, ReportLab, `qrcode[pil]`, `httpx`, `python-dotenv`, `pytest`.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, `lucide-react`.

```mermaid
flowchart LR
    A["WhatsApp / Email / Web Enquiry (EN / HI / MR)"] --> B["FastAPI /api/leads/ingest"]
    B --> C{"Dual-Mode Extractor"}
    C -- "LLM_BASE_URL set" --> D["OpenAI / Ollama JSON Mode"]
    C -- "Offline / Fallback" --> E["Deterministic Rule Fallback"]
    D --> F["SQLite (Leads, Customers, Catalog)"]
    E --> F
    F --> G["Deterministic Pricing Engine (GST, Margin, Credit, UPI)"]
    G --> H["ReportLab A4 PDF + UPI QR"]
    G --> I["React Kanban + Quote Drawer + AR Aging"]
```

---

## 4. Step-by-Step Setup & Run Instructions

### Prerequisites
- Python 3.11+
- Node.js 20+ and npm

### 1. Backend Setup & Tests
```bash
cd leadpulse-ai
pip install -r backend/requirements.txt
cp .env.example .env   # Optional: leave LLM_BASE_URL blank for offline rule_fallback

# Run unit & API smoke tests
pytest -v

# Start FastAPI server on http://localhost:8000
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

### 2. Frontend Setup
```bash
cd leadpulse-ai/frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser (Vite proxies `/api` and `/pdfs` to `http://localhost:8000`).

*(On Linux/macOS, you can also run `./start.sh` from `leadpulse-ai/`.)*

---

## 5. Demo Walkthrough Guide (3 Judge-Ready Scenarios)
1. **Clean Pune Order (EN) — Intra-State CGST+SGST:**
   - Click the **"Clean Pune Order (EN)"** preset chip in the Ingest Bar and click **Analyze & Create Lead**.
   - Observe `500 x BOX-5PLY-M` extracted, `12%` GST split into `CGST + SGST`, healthy margin (`29.17%`), `Net-30` terms, and instant Proforma PDF + UPI QR.
2. **Hinglish Discount + IGST Guardrail:**
   - Click **"Hinglish Discount + IGST Guardrail"** (`CUST-02`, Ahmedabad, Gujarat).
   - Observe `hi` language detection, inter-state `IGST (18%)`, and `LOW_MARGIN` guardrail triggered by the `12%` discount request. Click **Manager Approve & Unlock Send** to clear the gate, then **Convert to Invoice**.
3. **Marathi Overdue + Missing Spec:**
   - Click **"Marathi Overdue + Missing Spec"** (`CUST-03`, Nashik).
   - Observe `mr` language detection, `missing_fields` alert (`exact_quantity`, `dimensions_or_ply_spec`), and `OVERDUE_60_PLUS` forcing **100% Advance** terms. Open **Receivables & Aging** to copy 1-click EN/HI/MR WhatsApp payment reminders or mark overdue invoices paid.

---

## 6. API Endpoints Summary
- `GET /api/health` — Service status, LLM mode, DB record counts
- `GET /api/catalog` & `GET /api/customers` — Seeded SKUs and B2B accounts
- `GET /api/leads` & `POST /api/leads/ingest` — Lead list with live SLA & multilingual extraction
- `PATCH /api/leads/{lead_id}/stage` — Move lead stage on Kanban
- `POST /api/quotes/generate` — Deterministic quote calculation + PDF/UPI QR generation
- `POST /api/quotes/{quote_id}/approve` — Manager approval gate
- `POST /api/quotes/{quote_id}/convert-invoice` — Create invoice & update customer AR
- `GET /api/quotes/{quote_id}/pdf` — Inline A4 Proforma Invoice PDF
- `GET /api/invoices` & `POST /api/invoices/{invoice_id}/mark-paid` — AR ledger & settlement
- `GET /api/finance/summary` — AR aging buckets, DSO, weighted 30d cash inflow, reminders

---

## 7. Open-Source, Third-Party Services & AI Tools Disclosure
- **Open-Source Frameworks & Libraries:** FastAPI, Uvicorn, Pydantic, SQLite (`sqlite3`), ReportLab, `qrcode` + Pillow, `httpx`, `python-dotenv`, `pytest`, React, TypeScript, Vite, Tailwind CSS, and `lucide-react`.
- **Optional External Services:** Optional OpenAI-compatible or local Ollama LLM endpoint (`LLM_BASE_URL`), disabled by default in favor of the built-in offline `rule_fallback` engine. All customer, GSTIN, and UPI data in this repository is strictly **synthetic demo data**.
- **AI Tools Disclosure:** AI coding assistance was used during development to accelerate scaffolding and UI implementation; all deterministic pricing, GST split, credit guardrail, and API behaviors were independently verified and tested via `pytest -v`.
