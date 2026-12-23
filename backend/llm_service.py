from __future__ import annotations

import json
import os
import re
from typing import Any, Literal

import httpx

from backend.models import CatalogSKU, Customer, ExtractionPayload, LineItemInput

# Keyword mappings for deterministic rule_fallback SKU matching
KEYWORD_SKU_MAP: list[tuple[list[str], str]] = [
    (["7-ply", "7 ply", "heavy duty export box", "export box"], "BOX-7PLY-L"),
    (["5-ply", "5 ply", "5ply", "medium box", "corrugated box", "box", "boxes", "पेट्या", "बॉक्स"], "BOX-5PLY-M"),
    (["3-ply", "3 ply", "small box"], "BOX-3PLY-S"),
    (["machine stretch", "stretch film", "stretch wrap", "str-film"], "STR-FILM-500"),
    (["manual stretch", "hand stretch"], "STR-FILM-MAN"),
    (["heavy duty brown tape", "72mm tape"], "BOPP-TAPE-72"),
    (["bopp", "packing tape", "tape", "टेप"], "BOPP-TAPE-48"),
    (["anti-static bubble", "1.5m bubble"], "BUB-WRAP-15M"),
    (["bubble wrap", "bubble roll", "बबल"], "BUB-WRAP-1M"),
    (["pet strap", "pet strapping", "15.5mm"], "PET-STRAP-15"),
    (["pp strap", "strapping", "strap", "पट्टी"], "PP-STRAP-12"),
    (["euro pallet", "1200x800"], "WOOD-PAL-EURO"),
    (["wooden pallet", "pallet", "pinewood", "पॅलेट"], "WOOD-PAL-STD"),
    (["kraft paper", "kraft roll", "120 gsm", "क्राफ्ट"], "KRAFT-ROLL-120"),
    (["shrink film", "ldpe shrink"], "LDPE-SHRINK-50"),
    (["epe foam", "foam sheet"], "EPE-FOAM-5MM"),
    (["edge protector", "corner protector"], "EDGE-PROT-50"),
    (["silica gel", "desiccant"], "SILICA-GEL-10G"),
]

MARATHI_HINTS = [
    "पाहिजे", "किती", "कृपया", "किंमत", "पाठवा", "आहे", "नाही", "दर",
    "बॉक्स", "लवकर", "द्या", "आमच्या", "मला", "सांगा", "पेट्या",
    "pahije", "krupaya", "kimmat", "pathva", "lavkar", "ahe", "dya", "kiti", "aamchya",
]

HINDI_HINGLISH_HINTS = [
    "chahiye", "bhejo", "bhejiye", "kitna", "kitne", "bhaiya", "bhai", "ji",
    "jaldi", "dena", "karo", "kijiye", "hai", "aur", "ka", "ki", "ke",
    "chhoot", "discount chahiye", "rate batao", "maal", "bhej",
    "चाहिए", "भेजो", "कितना", "जल्दी", "दर", "दीजिए",
]


def is_llm_configured() -> bool:
    return bool(os.getenv("LLM_BASE_URL", "").strip())


def detect_language(text: str, preferred_lang: str = "en") -> Literal["en", "hi", "mr"]:
    lower = text.lower()
    if any(tok in lower for tok in MARATHI_HINTS):
        return "mr"
    if any(re.search(rf"\b{re.escape(tok)}\b", lower) for tok in HINDI_HINGLISH_HINTS if tok.isascii()) or any(
        tok in lower for tok in HINDI_HINGLISH_HINTS if not tok.isascii()
    ):
        return "hi"
    # Devanagari Unicode fallback using preferred_lang
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "mr" if preferred_lang == "mr" else "hi"
    if preferred_lang in ("en", "hi", "mr") and len(text.split()) < 4:
        return preferred_lang  # type: ignore[return-value]
    return "en"


def detect_urgency(text: str) -> Literal["low", "medium", "high"]:
    lower = text.lower()
    high_terms = ["urgent", "asap", "today", "immediately", "jaldi", "lavkar", "तुरंत", "लवकर", "dispatch today"]
    med_terms = ["soon", "this week", "priority", "2 days", "kal", "udya"]
    if any(t in lower for t in high_terms):
        return "high"
    if any(t in lower for t in med_terms):
        return "medium"
    return "low"


def _extract_discount_pct(text: str) -> float:
    patterns = [
        r"(\d+(?:\.\d+)?)\s*%\s*(?:discount|off|disc|chhoot|सवलत|छूट)",
        r"(?:discount|off|disc|chhoot)\s*(?:of\s*)?(\d+(?:\.\d+)?)\s*%",
        r"(\d+(?:\.\d+)?)\s*%\s*(?:kam|less)",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            val = float(m.group(1))
            if 0.0 <= val <= 50.0:
                return val
    return 0.0


def _strip_skus_and_percents(text: str, catalog_by_sku: dict[str, CatalogSKU]) -> str:
    cleaned = re.sub(r"\d+(?:\.\d+)?\s*%", " ", text)
    for sku_code in sorted(catalog_by_sku.keys(), key=len, reverse=True):
        cleaned = re.sub(re.escape(sku_code), " ", cleaned, flags=re.IGNORECASE)
    return cleaned


def _extract_unit_quantities(cleaned_text: str) -> list[int]:
    unit_matches = re.findall(
        r"\b(\d{1,6})\s*(?:rolls?|boxes|pcs|nos|units?|sheets?|kg|qty|x|नग|रोल)\b",
        cleaned_text,
        flags=re.IGNORECASE,
    )
    if unit_matches:
        return [int(n) for n in unit_matches if int(n) > 0]
    prefix_qty_matches = re.findall(
        r"\b(?:qty|quantity)\s*[:=-]?\s*(\d{1,6})\b",
        cleaned_text,
        flags=re.IGNORECASE,
    )
    if prefix_qty_matches:
        return [int(n) for n in prefix_qty_matches if int(n) > 0]
    standalone = re.findall(r"\b(\d{2,5})\b", cleaned_text)
    return [int(n) for n in standalone if int(n) >= 10]


def _extract_rule_based(
    raw_message: str,
    customer: Customer,
    catalog_by_sku: dict[str, CatalogSKU],
) -> ExtractionPayload:
    lang = detect_language(raw_message, customer.preferred_lang)
    urgency = detect_urgency(raw_message)
    discount_pct = _extract_discount_pct(raw_message)

    found_lines: dict[str, LineItemInput] = {}
    upper_msg = raw_message.upper()
    cleaned_for_qty = _strip_skus_and_percents(raw_message, catalog_by_sku)
    candidate_qtys = _extract_unit_quantities(cleaned_for_qty)

    # 1. Explicit SKU matches
    for sku_code in catalog_by_sku:
        if sku_code in upper_msg:
            # Look for quantity right before or after SKU (case-insensitive)
            qty_match = re.search(
                rf"(\d{{1,6}})\s*(?:x|nos|pcs|rolls?|boxes|units?|sheets?|kg|qty)?\s*{re.escape(sku_code)}|{re.escape(sku_code)}\s*(?:-|x|:)?\s*(\d{{1,6}})",
                raw_message,
                flags=re.IGNORECASE,
            )
            qty = 0
            if qty_match:
                qty = int(qty_match.group(1) or qty_match.group(2))
            elif candidate_qtys:
                qty = candidate_qtys[0]

            if qty > 0:
                found_lines[sku_code] = LineItemInput(sku=sku_code, qty=qty, discount_pct=discount_pct)
            else:
                found_lines[sku_code] = LineItemInput(
                    sku=sku_code, qty=catalog_by_sku[sku_code].moq, discount_pct=discount_pct
                )

    # 2. Natural-language keyword matches if no explicit SKU found
    lower_msg = raw_message.lower()
    if not found_lines:
        for keywords, sku_code in KEYWORD_SKU_MAP:
            if any(kw in lower_msg for kw in keywords):
                qty = candidate_qtys[0] if candidate_qtys else 0
                if qty > 0:
                    found_lines[sku_code] = LineItemInput(sku=sku_code, qty=qty, discount_pct=discount_pct)
                else:
                    found_lines[sku_code] = LineItemInput(
                        sku=sku_code, qty=catalog_by_sku[sku_code].moq, discount_pct=discount_pct
                    )
                break

    # 3. Missing fields detection
    missing_fields: list[str] = []
    has_explicit_qty = len(candidate_qtys) > 0
    if not has_explicit_qty:
        missing_fields.append("exact_quantity")

    vague_spec_words = ["box", "boxes", "packaging", "material", "बॉक्स", "पेट्या", "सामान"]
    has_specific_sku_or_ply = any(sku in upper_msg for sku in catalog_by_sku) or bool(
        re.search(r"\b[357]-?ply\b|\b\d+mm\b|\b\d+x\d+", lower_msg)
    )
    if any(w in lower_msg for w in vague_spec_words) and not has_specific_sku_or_ply:
        missing_fields.append("dimensions_or_ply_spec")

    if not found_lines:
        missing_fields.append("sku_or_product_name")

    # 4. Multilingual Reply Draft + 3-bullet Call Script
    reply_draft, call_script = _build_templates(
        lang=lang,
        customer=customer,
        lines=list(found_lines.values()),
        missing_fields=missing_fields,
        discount_pct=discount_pct,
        catalog_by_sku=catalog_by_sku,
    )

    return ExtractionPayload(
        detected_lang=lang,
        urgency=urgency,
        requested_lines=list(found_lines.values()),
        missing_fields=missing_fields,
        reply_draft=reply_draft,
        call_script=call_script,
        extraction_mode="rule_fallback",
        notes="Extracted deterministically via offline rule_fallback engine.",
    )


MISSING_FIELD_LABELS = {
    "exact_quantity": "exact quantity",
    "dimensions_or_ply_spec": "dimensions or ply specification",
    "sku_or_product_name": "SKU or product name",
}


def _format_missing_fields(missing_fields: list[str]) -> str:
    return ", ".join(MISSING_FIELD_LABELS.get(f, f.replace("_", " ")) for f in missing_fields)


def _build_templates(
    lang: Literal["en", "hi", "mr"],
    customer: Customer,
    lines: list[LineItemInput],
    missing_fields: list[str],
    discount_pct: float,
    catalog_by_sku: dict[str, CatalogSKU],
) -> tuple[str, list[str]]:
    sku_summary = ", ".join(
        f"{l.qty} {catalog_by_sku[l.sku].unit} of {l.sku}" if l.sku in catalog_by_sku else f"{l.qty} x {l.sku}"
        for l in lines
    ) or "your packaging requirement"

    missing_readable = _format_missing_fields(missing_fields)

    missing_note_en = (
        f" Before we finalize the Proforma Invoice, please confirm: {missing_readable}."
        if missing_fields
        else " Our team has prepared your GST-compliant Proforma Invoice for immediate review."
    )
    missing_note_hi = (
        f" Proforma Invoice finalize karne se pehle kripya yeh details confirm karein: {missing_readable}."
        if missing_fields
        else " Humne aapka GST Proforma Invoice ready kar diya hai aur abhi share kar rahe hain."
    )
    missing_note_mr = (
        f" Proforma Invoice final karnyapurvi krupaya he tapshil confirm kara: {missing_readable}."
        if missing_fields
        else " Aamhi tumcha GST Proforma Invoice tayar kela aahe ani lagech pathvat aahot."
    )

    if lang == "hi":
        reply = (
            f"Namaste {customer.contact_name} ji ({customer.company_name}),\n"
            f"Aapki enquiry ({sku_summary}) ke liye dhanyavaad! "
            f"Krsna Packaging Pune ki taraf se humne aapki request priority par li hai.{missing_note_hi}\n"
            f"Kripya batayein agar aapko dispatch schedule ya UPI advance link chahiye."
        )
        script = [
            f"Greet {customer.contact_name} ji in Hinglish and acknowledge the 15-min SLA response for {sku_summary}.",
            (
                f"Clarify missing specs ({missing_readable}) before locking production."
                if missing_fields
                else f"Confirm SKU specs, MOQ, and {discount_pct:.0f}% discount guardrail (IGST/CGST as applicable)."
            ),
            (
                "Explain 100% Advance policy due to 60+ day overdue balance and share UPI QR link."
                if customer.has_overdue_60_plus
                else "Confirm payment terms and send Proforma Invoice PDF with UPI advance QR."
            ),
        ]
    elif lang == "mr":
        reply = (
            f"Namaskar {customer.contact_name} ({customer.company_name}),\n"
            f"Tumchya enquiry ({sku_summary}) baddal dhanyavaad! "
            f"Krsna Packaging Pune kadun aamhi tumchi request tatkal process karat aahot.{missing_note_mr}\n"
            f"Krupaya dispatch tarikh ani payment details confirm karavyat."
        )
        script = [
            f"Greet {customer.contact_name} in Marathi-EN and confirm rapid 15-min SLA follow-up for {sku_summary}.",
            (
                f"Ask for missing details ({missing_readable}) before locking production."
                if missing_fields
                else "Verify SKU quantity, MOQ, and applicable Maharashtra CGST+SGST / IGST."
            ),
            (
                "Politely inform about 100% Advance requirement due to overdue invoices >60 days and share UPI QR."
                if customer.has_overdue_60_plus
                else "Confirm credit limit standing and send Proforma Invoice PDF with UPI payment QR."
            ),
        ]
    else:
        reply = (
            f"Dear {customer.contact_name} ({customer.company_name}),\n"
            f"Thank you for your enquiry regarding {sku_summary} with Krsna Packaging & Industrial Pvt Ltd (Pune).{missing_note_en}\n"
            f"Please let us know if you would like us to lock dispatch capacity via the attached Proforma Invoice & UPI advance link."
        )
        script = [
            f"Open with {customer.contact_name} acknowledging receipt within our 15-min SLA for {sku_summary}.",
            (
                f"Resolve missing fields ({missing_readable}) so engineering can confirm exact unit pricing."
                if missing_fields
                else f"Review line pricing, {discount_pct:.0f}% requested discount, and GST ({'CGST+SGST' if customer.state_code == '27' else 'IGST'})."
            ),
            (
                "Flag 60+ day overdue account status and request 100% Advance via UPI QR before dispatch."
                if customer.has_overdue_60_plus
                else "Confirm Net-30 / Advance terms and close on UPI advance payment."
            ),
        ]

    return reply, script


def extract_lead_intelligence(
    raw_message: str,
    customer: Customer,
    catalog_by_sku: dict[str, CatalogSKU],
) -> ExtractionPayload:
    """Dual-mode extractor: uses OpenAI-compatible/Ollama LLM if configured, else deterministic rule_fallback."""
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    if not base_url:
        return _extract_rule_based(raw_message, customer, catalog_by_sku)

    api_key = os.getenv("LLM_API_KEY", "ollama")
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    sku_list_str = ", ".join(f"{s.sku} ({s.name}, MOQ {s.moq})" for s in catalog_by_sku.values())

    system_prompt = (
        "You are an Indian B2B Packaging CRM extraction assistant. "
        "Return ONLY valid JSON with keys: detected_lang ('en'|'hi'|'mr'), "
        "urgency ('low'|'medium'|'high'), requested_lines ([{sku, qty, discount_pct}]), "
        "missing_fields (list of strings), reply_draft (polite reply in detected_lang), "
        "call_script (array of exactly 3 concise bullet strings). "
        "Do NOT perform price or tax math. Available SKUs: " + sku_list_str
    )

    try:
        endpoint = f"{base_url.rstrip('/')}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": f"Customer: {customer.company_name} ({customer.city}, {customer.state_name}). Message: {raw_message}",
                },
            ],
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }

        with httpx.Client(timeout=12.0) as client:
            resp = client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = json.loads(content)

            valid_lines: list[LineItemInput] = []
            for item in parsed.get("requested_lines", []):
                sku_code = str(item.get("sku", "")).strip().upper()
                if sku_code in catalog_by_sku:
                    qty = max(1, int(item.get("qty", catalog_by_sku[sku_code].moq)))
                    disc = max(0.0, min(50.0, float(item.get("discount_pct", 0.0))))
                    valid_lines.append(LineItemInput(sku=sku_code, qty=qty, discount_pct=disc))

            lang = parsed.get("detected_lang", "en")
            if lang not in ("en", "hi", "mr"):
                lang = "en"
            urg = parsed.get("urgency", "medium")
            if urg not in ("low", "medium", "high"):
                urg = "medium"

            script = [str(s) for s in parsed.get("call_script", [])][:3]
            while len(script) < 3:
                script.append("Confirm SKU specs, payment terms, and share UPI advance QR.")

            return ExtractionPayload(
                detected_lang=lang,
                urgency=urg,
                requested_lines=valid_lines,
                missing_fields=[str(m) for m in parsed.get("missing_fields", [])],
                reply_draft=str(parsed.get("reply_draft", "")),
                call_script=script,
                extraction_mode="llm",
                notes=f"Extracted via LLM model '{model}'.",
            )
    except Exception:
        # Seamless zero-flake fallback
        return _extract_rule_based(raw_message, customer, catalog_by_sku)
