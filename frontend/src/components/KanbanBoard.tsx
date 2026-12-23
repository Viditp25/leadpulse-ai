import { useEffect, useState } from 'react'
import { AlertTriangle, Clock, FileCheck2, ShieldAlert } from 'lucide-react'
import { formatINR } from '../api'
import type { Lead, LeadStage } from '../types'

interface KanbanBoardProps {
  leads: Lead[]
  loading?: boolean
  onSelectLead: (lead: Lead) => void
}

const COLUMNS: Array<{ id: LeadStage; title: string; dotColor: string }> = [
  { id: 'new', title: 'New Lead', dotColor: 'bg-slate-400' },
  { id: 'qualified', title: 'Qualified', dotColor: 'bg-indigo-600' },
  { id: 'quote_sent', title: 'Quote Sent', dotColor: 'bg-amber-500' },
  { id: 'invoiced', title: 'Invoiced', dotColor: 'bg-sky-600' },
  { id: 'paid', title: 'Paid', dotColor: 'bg-emerald-600' },
]

const LANG_BADGE: Record<string, { label: string; cls: string }> = {
  en: { label: 'EN', cls: 'bg-slate-100 text-slate-800 border-slate-300' },
  hi: { label: 'HI', cls: 'bg-amber-50 text-amber-900 border-amber-300' },
  mr: { label: 'MR', cls: 'bg-indigo-50 text-indigo-800 border-indigo-300' },
}

const MISSING_FIELD_LABELS: Record<string, string> = {
  exact_quantity: 'exact quantity',
  dimensions_or_ply_spec: 'dimensions or ply specification',
  sku_or_product_name: 'SKU or product name',
}

function formatMissingFields(fields: string[]): string {
  return fields.map((f) => MISSING_FIELD_LABELS[f] ?? f.replace(/_/g, ' ')).join(', ')
}

function formatSlaCountdown(seconds: number): string {
  if (seconds <= 0) return 'SLA Breached'
  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

export function KanbanBoard({ leads, loading = false, onSelectLead }: KanbanBoardProps) {
  const [tickOffset, setTickOffset] = useState(0)

  useEffect(() => {
    const timer = setInterval(() => {
      setTickOffset((prev) => prev + 1)
    }, 1000)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    setTickOffset(0)
  }, [leads])

  return (
    <section
      aria-label="Quote-to-Cash Pipeline"
      className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5"
    >
      {COLUMNS.map((col) => {
        const colLeads = leads.filter((l) => l.stage === col.id)
        return (
          <div
            key={col.id}
            className="flex min-h-[380px] flex-col rounded-xl border border-slate-200 bg-slate-100/80 p-3"
          >
            <div className="mb-3 flex items-center justify-between px-1">
              <div className="flex items-center gap-2">
                <span className={`h-2.5 w-2.5 rounded-full ${col.dotColor}`} />
                <h3 className="text-xs font-bold text-slate-800">{col.title}</h3>
              </div>
              <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-xs font-semibold text-slate-700 tabular-nums">
                {colLeads.length}
              </span>
            </div>

            <div className="flex flex-1 flex-col gap-2.5">
              {loading && leads.length === 0 ? (
                <div className="h-32 animate-pulse rounded-lg border border-slate-200 bg-white/80 p-3" />
              ) : colLeads.length === 0 ? (
                <div className="flex flex-1 flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-white/40 p-4 text-center">
                  <p className="text-xs font-medium text-slate-500">No deals in {col.title}</p>
                  <p className="mt-0.5 text-[11px] text-slate-400">
                    Ingest an enquiry or advance a quote to populate.
                  </p>
                </div>
              ) : (
                colLeads.map((lead) => {
                  const remaining = lead.sla_remaining_seconds - tickOffset
                  const isTerminal = lead.stage === 'paid' || lead.stage === 'invoiced'
                  const slaBadgeClass = isTerminal
                    ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                    : remaining <= 0
                      ? 'bg-rose-50 text-rose-800 border-rose-200'
                      : remaining <= 300
                        ? 'bg-amber-50 text-amber-900 border-amber-200'
                        : 'bg-emerald-50 text-emerald-800 border-emerald-200'

                  const quote = lead.latest_quote
                  const hasPendingApproval = Boolean(
                    quote && quote.approval_required && !quote.approval_approved
                  )
                  const langInfo = LANG_BADGE[lead.detected_lang] ?? LANG_BADGE.en

                  return (
                    <button
                      key={lead.id}
                      type="button"
                      onClick={() => onSelectLead(lead)}
                      className="flex flex-col gap-2 rounded-lg border border-slate-200 bg-white p-3.5 text-left shadow-sm transition hover:border-indigo-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-bold text-slate-900">
                            {lead.customer?.company_name ?? lead.customer_id}
                          </p>
                          <p className="text-xs text-slate-500">
                            {lead.customer?.city}, {lead.customer?.state_name} ({lead.channel})
                          </p>
                        </div>
                        <span
                          className={`shrink-0 rounded border px-1.5 py-0.5 text-[11px] font-bold ${langInfo.cls}`}
                        >
                          {langInfo.label}
                        </span>
                      </div>

                      <p className="line-clamp-2 text-xs leading-relaxed text-slate-600">
                        {lead.raw_message}
                      </p>

                      {lead.missing_fields.length > 0 && (
                        <div className="flex items-center gap-1.5 rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-900">
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-700" />
                          <span className="truncate">
                            Missing: {formatMissingFields(lead.missing_fields)}
                          </span>
                        </div>
                      )}

                      <div className="mt-0.5 flex flex-wrap items-center justify-between gap-1.5 border-t border-slate-100 pt-2">
                        {quote ? (
                          <div className="flex items-center gap-1.5">
                            <span className="text-xs font-bold text-slate-900 tabular-nums">
                              {formatINR(quote.grand_total)}
                            </span>
                            <span
                              className={`rounded px-1.5 py-0.5 text-[11px] font-semibold tabular-nums ${
                                quote.overall_margin_pct < 15
                                  ? 'bg-rose-50 text-rose-800'
                                  : 'bg-emerald-50 text-emerald-800'
                              }`}
                            >
                              {quote.overall_margin_pct.toFixed(1)}% GM
                            </span>
                          </div>
                        ) : (
                          <span className="text-[11px] font-medium text-slate-400">
                            Pending quote
                          </span>
                        )}

                        {hasPendingApproval ? (
                          <span
                            title="Manager Approval Required"
                            className="inline-flex items-center gap-1 rounded border border-rose-200 bg-rose-50 px-1.5 py-0.5 text-[11px] font-semibold text-rose-800"
                          >
                            <ShieldAlert className="h-3 w-3" />
                            Approval
                          </span>
                        ) : quote?.approval_approved ? (
                          <span className="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-[11px] font-semibold text-emerald-800">
                            <FileCheck2 className="h-3 w-3" />
                            PDF
                          </span>
                        ) : null}
                      </div>

                      <div className="flex items-center justify-between pt-0.5">
                        <span className="font-mono text-[11px] text-slate-400">{lead.id}</span>
                        <span
                          className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold tabular-nums ${slaBadgeClass}`}
                        >
                          <Clock className="h-3 w-3" />
                          {isTerminal ? 'SLA Met' : formatSlaCountdown(remaining)}
                        </span>
                      </div>
                    </button>
                  )
                })
              )}
            </div>
          </div>
        )
      })}
    </section>
  )
}
