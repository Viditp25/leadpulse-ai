import type {
  CatalogSKU,
  Channel,
  Customer,
  FinanceSummary,
  HealthStatus,
  Invoice,
  Lead,
  LeadStage,
  LineItemInput,
  Quote,
} from './types'

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...(options?.headers ?? {}),
    },
    ...options,
  })
  if (!res.ok) {
    const errText = await res.text()
    let message = `Request failed (${res.status})`
    try {
      const parsed = JSON.parse(errText)
      if (parsed.detail) message = parsed.detail
    } catch {
      if (errText) message = errText
    }
    throw new Error(message)
  }
  return res.json() as Promise<T>
}

export const api = {
  getHealth: () => request<HealthStatus>('/api/health'),
  getCatalog: () => request<CatalogSKU[]>('/api/catalog'),
  getCustomers: () => request<Customer[]>('/api/customers'),
  getLeads: () => request<Lead[]>('/api/leads'),
  ingestLead: (payload: { customer_id: string; raw_message: string; channel: Channel }) =>
    request<Lead>('/api/leads/ingest', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateLeadStage: (leadId: string, stage: LeadStage) =>
    request<Lead>(`/api/leads/${leadId}/stage`, {
      method: 'PATCH',
      body: JSON.stringify({ stage }),
    }),
  generateQuote: (payload: { lead_id: string; customer_id: string; lines: LineItemInput[] }) =>
    request<Quote>('/api/quotes/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  approveQuote: (quoteId: string) =>
    request<Quote>(`/api/quotes/${quoteId}/approve`, {
      method: 'POST',
    }),
  convertToInvoice: (quoteId: string) =>
    request<Invoice>(`/api/quotes/${quoteId}/convert-invoice`, {
      method: 'POST',
    }),
  getInvoices: () => request<Invoice[]>('/api/invoices'),
  markInvoicePaid: (invoiceId: string) =>
    request<Invoice>(`/api/invoices/${invoiceId}/mark-paid`, {
      method: 'POST',
    }),
  getFinanceSummary: () => request<FinanceSummary>('/api/finance/summary'),
}

export function formatINR(amount: number): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(amount)
}
