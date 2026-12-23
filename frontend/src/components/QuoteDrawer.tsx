import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  FileText,
  Loader2,
  PhoneCall,
  Plus,
  Receipt,
  ShieldAlert,
  Trash2,
  X,
} from 'lucide-react'
import { api, formatINR } from '../api'
import type { CatalogSKU, Invoice, Lead, LineItemInput, Quote } from '../types'

const LANG_DISPLAY: Record<string, string> = {
  en: 'English',
  hi: 'HI / Hinglish',
  mr: 'MR / Romanized',
}

const MISSING_FIELD_LABELS: Record<string, string> = {
  exact_quantity: 'exact quantity',
  dimensions_or_ply_spec: 'dimensions or ply specification',
  sku_or_product_name: 'SKU or product name',
}

function formatMissingFields(fields: string[]): string {
  return fields.map((f) => MISSING_FIELD_LABELS[f] ?? f.replace(/_/g, ' ')).join(', ')
}

interface QuoteDrawerProps {
  lead: Lead | null
  catalog: CatalogSKU[]
  invoices: Invoice[]
  onClose: () => void
  onRefresh: () => Promise<void>
}

export function QuoteDrawer({
  lead,
  catalog,
  invoices,
  onClose,
  onRefresh,
}: QuoteDrawerProps) {
  const [lines, setLines] = useState<LineItemInput[]>([])
  const [quote, setQuote] = useState<Quote | null>(null)
  const [copiedReply, setCopiedReply] = useState(false)
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [showPdfPreview, setShowPdfPreview] = useState(false)

  useEffect(() => {
    if (!lead) return
    setError(null)
    setShowPdfPreview(false)
    setQuote(lead.latest_quote)
    if (lead.latest_quote && lead.latest_quote.line_items.length > 0) {
      setLines(
        lead.latest_quote.line_items.map((li) => ({
          sku: li.sku,
          qty: li.qty,
          discount_pct: li.discount_pct,
        }))
      )
    } else if (lead.extracted_lines.length > 0) {
      setLines(lead.extracted_lines)
    } else if (catalog.length > 0) {
      setLines([{ sku: catalog[0].sku, qty: catalog[0].moq, discount_pct: 0 }])
    }
  }, [lead, catalog])

  useEffect(() => {
    if (!lead) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [lead, onClose])

  if (!lead) return null

  const linkedInvoice = quote
    ? invoices.find((inv) => inv.quote_id === quote.id)
    : undefined

  const handleCopyReply = async () => {
    try {
      await navigator.clipboard.writeText(lead.reply_draft)
      setCopiedReply(true)
      setTimeout(() => setCopiedReply(false), 1800)
    } catch {
      // ignore clipboard errors in restricted contexts
    }
  }

  const handleAddLine = () => {
    const firstUnused = catalog.find((c) => !lines.some((l) => l.sku === c.sku)) ?? catalog[0]
    if (!firstUnused) return
    setLines([...lines, { sku: firstUnused.sku, qty: firstUnused.moq, discount_pct: 0 }])
  }

  const handleRemoveLine = (idx: number) => {
    setLines(lines.filter((_, i) => i !== idx))
  }

  const handleLineChange = (idx: number, field: keyof LineItemInput, val: string | number) => {
    setLines(
      lines.map((l, i) => {
        if (i !== idx) return l
        if (field === 'sku') {
          const skuStr = String(val)
          const found = catalog.find((c) => c.sku === skuStr)
          return { ...l, sku: skuStr, qty: found ? found.moq : l.qty }
        }
        return { ...l, [field]: Number(val) }
      })
    )
  }

  const handleGenerateQuote = async () => {
    if (lines.length === 0) return
    setBusyAction('generate')
    setError(null)
    try {
      const generated = await api.generateQuote({
        lead_id: lead.id,
        customer_id: lead.customer_id,
        lines,
      })
      setQuote(generated)
      setShowPdfPreview(true)
      await onRefresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate quote PDF')
    } finally {
      setBusyAction(null)
    }
  }

  const handleApproveQuote = async () => {
    if (!quote) return
    setBusyAction('approve')
    setError(null)
    try {
      const updated = await api.approveQuote(quote.id)
      setQuote(updated)
      await onRefresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to approve quote')
    } finally {
      setBusyAction(null)
    }
  }

  const handleConvertInvoice = async () => {
    if (!quote) return
    setBusyAction('invoice')
    setError(null)
    try {
      await api.convertToInvoice(quote.id)
      await onRefresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to convert to invoice')
    } finally {
      setBusyAction(null)
    }
  }

  const handleMarkPaid = async () => {
    if (!linkedInvoice) return
    setBusyAction('paid')
    setError(null)
    try {
      await api.markInvoicePaid(linkedInvoice.id)
      await onRefresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to mark invoice paid')
    } finally {
      setBusyAction(null)
    }
  }

  const canConvertInvoice =
    quote &&
    (!quote.approval_required || quote.approval_approved) &&
    !linkedInvoice &&
    lead.stage !== 'invoiced' &&
    lead.stage !== 'paid'

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Quote workspace for ${lead.customer?.company_name ?? lead.customer_id}`}
      className="animate-fade-in fixed inset-0 z-50 flex justify-end bg-slate-900/45 backdrop-blur-[1px]"
    >
      <div className="animate-slide-in-right flex h-full w-full max-w-6xl flex-col bg-white shadow-2xl">
        {/* Drawer Header */}
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-bold text-slate-900">
                {lead.customer?.company_name ?? lead.customer_id}
              </h2>
              <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold capitalize text-indigo-800">
                {lead.stage.replace('_', ' ')}
              </span>
              <span className="rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                Extractor: {lead.extraction_mode}
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-600 tabular-nums">
              <span className="font-mono text-slate-500">{lead.id}</span> ·{' '}
              {lead.customer?.contact_name} ({lead.customer?.city}, {lead.customer?.state_name}, State{' '}
              {lead.customer?.state_code}) · Credit Limit:{' '}
              <strong className="text-slate-900">{formatINR(lead.customer?.credit_limit ?? 0)}</strong>{' '}
              · Unpaid:{' '}
              <strong className="text-slate-900">
                {formatINR(lead.customer?.current_unpaid_balance ?? 0)}
              </strong>
            </p>
          </div>
          <button
            type="button"
            aria-label="Close quote drawer"
            onClick={onClose}
            className="rounded-lg p-2 text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Drawer Split Body */}
        <div className="grid flex-1 grid-cols-1 overflow-y-auto lg:grid-cols-12">
          {/* Left Panel: Intelligence, Reply & Call Script */}
          <div className="space-y-4 border-b border-slate-200 bg-slate-50/80 p-6 lg:col-span-5 lg:border-b-0 lg:border-r">
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-xs font-bold text-slate-700">
                  Customer Enquiry ({lead.channel})
                </span>
                <span className="rounded border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-xs font-bold text-indigo-800">
                  {LANG_DISPLAY[lead.detected_lang] ?? lead.detected_lang.toUpperCase()}
                </span>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-3.5 text-sm leading-relaxed text-slate-800 shadow-sm">
                {lead.raw_message}
              </div>
            </div>

            {lead.missing_fields.length > 0 && (
              <div className="rounded-lg border border-amber-300 bg-amber-50 p-3.5">
                <div className="flex items-center gap-2 text-xs font-bold text-amber-900">
                  <AlertTriangle className="h-4 w-4 text-amber-700" />
                  Missing Specifications
                </div>
                <p className="mt-1 text-xs text-amber-900">
                  Confirm before production:{' '}
                  <span className="font-semibold">{formatMissingFields(lead.missing_fields)}</span>
                </p>
              </div>
            )}

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-xs font-bold text-slate-700">
                  Reply Draft ({LANG_DISPLAY[lead.detected_lang] ?? lead.detected_lang.toUpperCase()})
                </span>
                <button
                  type="button"
                  onClick={handleCopyReply}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 transition hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600"
                >
                  {copiedReply ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-600" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy Reply
                    </>
                  )}
                </button>
              </div>
              <pre className="whitespace-pre-wrap rounded-lg border border-slate-200 bg-white p-3.5 font-sans text-xs leading-relaxed text-slate-800 shadow-sm">
                {lead.reply_draft}
              </pre>
            </div>

            <div>
              <div className="mb-1.5 flex items-center gap-1.5">
                <PhoneCall className="h-3.5 w-3.5 text-indigo-700" />
                <span className="text-xs font-bold text-slate-700">
                  Inside-Sales Call Script
                </span>
              </div>
              <ul className="space-y-2 rounded-lg border border-slate-200 bg-white p-3.5 shadow-sm">
                {lead.call_script.map((bullet, idx) => (
                  <li key={idx} className="flex items-start gap-2.5 text-xs leading-relaxed text-slate-700">
                    <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-indigo-100 text-[10px] font-bold text-indigo-800 tabular-nums">
                      {idx + 1}
                    </span>
                    <span>{bullet}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* Right Panel: Deterministic Pricing, Guardrails & PDF */}
          <div className="space-y-4 p-6 lg:col-span-7">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-slate-900">
                Quote Line Items &amp; Deterministic GST Engine
              </h3>
              <button
                type="button"
                onClick={handleAddLine}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600"
              >
                <Plus className="h-3.5 w-3.5" />
                Add SKU Line
              </button>
            </div>

            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-xs font-semibold text-slate-600">
                  <tr>
                    <th className="px-3 py-2.5">SKU</th>
                    <th className="px-3 py-2.5 text-right">Qty</th>
                    <th className="px-3 py-2.5 text-right">Disc %</th>
                    <th className="px-3 py-2.5 text-right">MOQ</th>
                    <th className="px-3 py-2.5 text-right">List (INR)</th>
                    <th className="px-2 py-2.5" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 bg-white">
                  {lines.map((line, idx) => {
                    const skuMeta = catalog.find((c) => c.sku === line.sku)
                    return (
                      <tr key={`${line.sku}-${idx}`}>
                        <td className="px-3 py-2">
                          <select
                            aria-label={`Line ${idx + 1} SKU`}
                            value={line.sku}
                            onChange={(e) => handleLineChange(idx, 'sku', e.target.value)}
                            className="w-full min-w-[190px] rounded border border-slate-300 px-2 py-1.5 text-xs text-slate-900 focus:border-indigo-600 focus:outline-none"
                          >
                            {catalog.map((c) => (
                              <option key={c.sku} value={c.sku}>
                                {c.sku} — {c.name}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="px-3 py-2 text-right">
                          <input
                            type="number"
                            aria-label={`Line ${idx + 1} quantity`}
                            min={1}
                            value={line.qty}
                            onChange={(e) => handleLineChange(idx, 'qty', e.target.value)}
                            className="w-20 rounded border border-slate-300 px-2 py-1.5 text-right tabular-nums focus:border-indigo-600 focus:outline-none"
                          />
                        </td>
                        <td className="px-3 py-2 text-right">
                          <input
                            type="number"
                            aria-label={`Line ${idx + 1} discount percentage`}
                            min={0}
                            max={50}
                            step={0.5}
                            value={line.discount_pct}
                            onChange={(e) => handleLineChange(idx, 'discount_pct', e.target.value)}
                            className="w-16 rounded border border-slate-300 px-2 py-1.5 text-right tabular-nums focus:border-indigo-600 focus:outline-none"
                          />
                        </td>
                        <td className="px-3 py-2 text-right text-slate-500 tabular-nums">
                          {skuMeta?.moq ?? '—'}
                        </td>
                        <td className="px-3 py-2 text-right font-semibold text-slate-800 tabular-nums">
                          {skuMeta ? formatINR(skuMeta.list_price) : '—'}
                        </td>
                        <td className="px-2 py-2 text-right">
                          <button
                            type="button"
                            aria-label={`Remove line ${idx + 1}`}
                            onClick={() => handleRemoveLine(idx)}
                            disabled={lines.length <= 1}
                            className="rounded p-1 text-slate-400 transition hover:bg-rose-50 hover:text-rose-700 disabled:opacity-30"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleGenerateQuote}
                disabled={busyAction !== null || lines.length === 0}
                className="inline-flex items-center gap-2 rounded-lg bg-indigo-700 px-4 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 disabled:opacity-50"
              >
                {busyAction === 'generate' ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <FileText className="h-4 w-4" />
                )}
                Recalculate &amp; Generate PDF
              </button>

              {quote && (
                <>
                  <a
                    href={quote.pdf_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    Open PDF
                  </a>
                  <button
                    type="button"
                    onClick={() => setShowPdfPreview((p) => !p)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
                  >
                    {showPdfPreview ? 'Hide PDF Preview' : 'Preview PDF'}
                  </button>
                </>
              )}
            </div>

            {error && (
              <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800">
                {error}
              </div>
            )}

            {/* Calculated Quote Summary */}
            {quote && (
              <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-mono text-xs text-slate-500">{quote.id}</span>
                    <h4 className="text-sm font-bold text-slate-900">
                      Calculated Tax &amp; Margin Summary
                    </h4>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-800">
                      Terms: {quote.payment_terms}
                    </span>
                    <span
                      className={`rounded-full border px-2.5 py-1 text-xs font-bold tabular-nums ${
                        quote.overall_margin_pct < 15
                          ? 'border-rose-200 bg-rose-50 text-rose-800'
                          : 'border-emerald-200 bg-emerald-50 text-emerald-800'
                      }`}
                    >
                      Margin: {quote.overall_margin_pct.toFixed(2)}%
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="text-xs text-slate-500">Subtotal</p>
                    <p className="mt-0.5 text-sm font-bold text-slate-900 tabular-nums">
                      {formatINR(quote.subtotal)}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="text-xs text-slate-500">
                      {quote.igst > 0 ? 'IGST (Inter-State)' : 'CGST + SGST'}
                    </p>
                    <p className="mt-0.5 text-sm font-bold text-slate-900 tabular-nums">
                      {quote.igst > 0
                        ? formatINR(quote.igst)
                        : `${formatINR(quote.cgst)} + ${formatINR(quote.sgst)}`}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="text-xs text-slate-500">Grand Total</p>
                    <p className="mt-0.5 text-sm font-bold text-indigo-800 tabular-nums">
                      {formatINR(quote.grand_total)}
                    </p>
                  </div>
                  <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3">
                    <p className="text-xs font-medium text-indigo-800 tabular-nums">
                      UPI Advance ({Math.round(quote.advance_pct * 100)}%)
                    </p>
                    <p className="mt-0.5 text-sm font-bold text-indigo-950 tabular-nums">
                      {formatINR(quote.advance_amount)}
                    </p>
                  </div>
                </div>

                {/* Guardrail Approval Gate */}
                {quote.approval_required && (
                  <div
                    className={`rounded-lg border p-3.5 ${
                      quote.approval_approved
                        ? 'border-emerald-200 bg-emerald-50'
                        : 'border-rose-200 bg-rose-50'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        {quote.approval_approved ? (
                          <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                        ) : (
                          <ShieldAlert className="h-4 w-4 text-rose-700" />
                        )}
                        <span
                          className={`text-xs font-bold ${
                            quote.approval_approved ? 'text-emerald-900' : 'text-rose-900'
                          }`}
                        >
                          {quote.approval_approved
                            ? 'Manager Approved — Quote Unlocked'
                            : 'Guardrail Triggered — Manager Approval Required'}
                        </span>
                      </div>

                      {!quote.approval_approved && (
                        <button
                          type="button"
                          onClick={handleApproveQuote}
                          disabled={busyAction !== null}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:bg-rose-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-600 disabled:opacity-50"
                        >
                          {busyAction === 'approve' ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <CheckCircle2 className="h-3.5 w-3.5" />
                          )}
                          Approve &amp; Unlock Quote
                        </button>
                      )}
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {quote.approval_flags.map((flag, i) => (
                        <span
                          key={i}
                          className="rounded border border-rose-200 bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-rose-900"
                        >
                          {flag}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {/* Invoice / Payment Actions */}
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-3">
                  <div className="text-xs text-slate-600">
                    {linkedInvoice ? (
                      <span>
                        Invoice <strong className="font-mono text-slate-900">{linkedInvoice.id}</strong> · Status:{' '}
                        <strong className="uppercase text-slate-900">{linkedInvoice.status}</strong>
                      </span>
                    ) : !quote.approval_required || quote.approval_approved ? (
                      <span>Approved quote ready for Tax Invoice conversion</span>
                    ) : (
                      <span className="font-medium text-rose-800">
                        Approval required before converting to invoice.
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    {canConvertInvoice && (
                      <button
                        type="button"
                        onClick={handleConvertInvoice}
                        disabled={busyAction !== null}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-emerald-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 disabled:opacity-50"
                      >
                        {busyAction === 'invoice' ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Receipt className="h-3.5 w-3.5" />
                        )}
                        Convert to Invoice
                      </button>
                    )}

                    {linkedInvoice && linkedInvoice.status !== 'paid' && (
                      <button
                        type="button"
                        onClick={handleMarkPaid}
                        disabled={busyAction !== null}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-700 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 disabled:opacity-50"
                      >
                        {busyAction === 'paid' ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        )}
                        Mark Invoice Paid
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}

            {quote && showPdfPreview && (
              <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-100">
                <iframe
                  title={`PDF Preview ${quote.id}`}
                  src={quote.pdf_url}
                  className="h-[420px] w-full"
                />
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
