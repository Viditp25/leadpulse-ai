export type LanguageCode = 'en' | 'hi' | 'mr'
export type LeadStage = 'new' | 'qualified' | 'quote_sent' | 'invoiced' | 'paid'
export type Channel = 'whatsapp' | 'email' | 'web'

export interface Customer {
  id: string
  company_name: string
  contact_name: string
  phone: string
  email: string
  city: string
  state_name: string
  state_code: string
  gstin: string
  preferred_lang: LanguageCode
  credit_limit: number
  current_unpaid_balance: number
  has_overdue_60_plus: number
}

export interface CatalogSKU {
  sku: string
  name: string
  category: string
  unit: string
  hsn_code: string
  cost_price: number
  list_price: number
  min_margin_pct: number
  moq: number
  gst_rate_pct: number
}

export interface LineItemInput {
  sku: string
  qty: number
  discount_pct: number
}

export interface QuoteLineResult {
  sku: string
  name: string
  hsn_code: string
  unit: string
  qty: number
  list_price: number
  cost_price: number
  discount_pct: number
  net_unit_price: number
  line_subtotal: number
  line_cost: number
  gst_rate_pct: number
  line_tax: number
  line_total: number
  gross_margin_pct: number
}

export interface Quote {
  id: string
  lead_id: string
  customer_id: string
  line_items: QuoteLineResult[]
  subtotal: number
  cgst: number
  sgst: number
  igst: number
  grand_total: number
  overall_margin_pct: number
  payment_terms: string
  advance_pct: number
  advance_amount: number
  approval_required: boolean
  approval_approved: boolean
  approval_flags: string[]
  upi_uri: string
  pdf_filename: string
  pdf_url: string
  created_at: string
}

export interface Lead {
  id: string
  customer_id: string
  raw_message: string
  channel: Channel
  detected_lang: LanguageCode
  extracted_lines: LineItemInput[]
  missing_fields: string[]
  reply_draft: string
  call_script: string[]
  extraction_mode: 'llm' | 'rule_fallback'
  stage: LeadStage
  created_at: string
  sla_deadline: string
  sla_remaining_seconds: number
  urgency: 'low' | 'medium' | 'high'
  customer: Customer | null
  latest_quote: Quote | null
}

export interface Invoice {
  id: string
  quote_id: string
  customer_id: string
  amount_due: number
  issued_date: string
  due_date: string
  paid_at: string | null
  status: 'pending' | 'overdue' | 'paid'
  company_name: string
  contact_name: string
  preferred_lang: LanguageCode
  city: string
  age_days: number
  reminders: Record<LanguageCode, string>
}

export interface OverdueReminderItem {
  invoice_id: string
  customer_id: string
  company_name: string
  preferred_lang: LanguageCode
  amount_due: number
  age_days: number
  due_date: string
  reminders: Record<LanguageCode, string>
}

export interface FinanceSummary {
  total_unpaid_ar: number
  bucket_0_30: number
  bucket_31_60: number
  bucket_60_plus: number
  dso_estimate_days: number
  weighted_30d_cash_inflow: number
  overdue_reminders: OverdueReminderItem[]
}

export interface HealthStatus {
  status: string
  llm_configured: boolean
  db_counts: Record<string, number>
}
