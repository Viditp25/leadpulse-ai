import { useEffect, useState } from 'react'
import { Check, CheckCircle2, Copy, Loader2, X } from 'lucide-react'
import { api, formatINR } from '../api'
import type { Invoice, LanguageCode } from '../types'

const LANG_BUTTON_LABELS: Record<LanguageCode, string> = {
  en: 'EN',
  hi: 'HI / Hinglish',
  mr: 'MR / Romanized',
}

interface ReceivablesModalProps {
  open: boolean
  invoices: Invoice[]
  onClose: () => void
  onRefresh: () => Promise<void>
}

export function ReceivablesModal({
  open,
  invoices,
  onClose,
  onRefresh,
}: ReceivablesModalProps) {
  const [copiedKey, setCopiedKey] = useState<string | null>(null)
  const [markingId, setMarkingId] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open) return null

  const handleCopyReminder = async (inv: Invoice, lang: LanguageCode) => {
    const key = `${inv.id}-${lang}`
    try {
      await navigator.clipboard.writeText(inv.reminders[lang])
      setCopiedKey(key)
      setTimeout(() => setCopiedKey(null), 1600)
    } catch {
      // ignore clipboard errors
    }
  }

  const handleMarkPaid = async (invoiceId: string) => {
    setMarkingId(invoiceId)
    try {
      await api.markInvoicePaid(invoiceId)
      await onRefresh()
    } finally {
      setMarkingId(null)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Receivables and AR Aging Ledger"
      className="animate-fade-in fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-[1px]"
    >
      <div className="flex max-h-[88vh] w-full max-w-5xl flex-col rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div>
            <h2 className="text-lg font-bold text-slate-900">
              Receivables &amp; AR Aging Ledger
            </h2>
            <p className="text-xs text-slate-500">
              Copy 1-click EN, HI, or MR WhatsApp payment reminders or settle open invoices
            </p>
          </div>
          <button
            type="button"
            aria-label="Close receivables modal"
            onClick={onClose}
            className="rounded-lg p-2 text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="overflow-y-auto p-6">
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-xs font-semibold text-slate-600">
                <tr>
                  <th className="px-4 py-3">Invoice</th>
                  <th className="px-4 py-3">Customer</th>
                  <th className="px-4 py-3 text-right">Amount Due</th>
                  <th className="px-4 py-3 text-right">Age</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">WhatsApp Reminder</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 bg-white">
                {invoices.map((inv) => {
                  const statusBadge =
                    inv.status === 'paid'
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : inv.age_days > 60 || inv.status === 'overdue'
                        ? 'bg-rose-50 text-rose-800 border-rose-200'
                        : 'bg-amber-50 text-amber-900 border-amber-200'

                  return (
                    <tr key={inv.id} className="hover:bg-slate-50/80">
                      <td className="px-4 py-3 font-mono font-semibold text-slate-900">
                        {inv.id}
                      </td>
                      <td className="px-4 py-3">
                        <p className="font-semibold text-slate-900">{inv.company_name}</p>
                        <p className="text-[11px] text-slate-500">
                          {inv.city} · Due {inv.due_date}
                        </p>
                      </td>
                      <td className="px-4 py-3 text-right font-bold text-slate-900 tabular-nums">
                        {formatINR(inv.amount_due)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-slate-600">
                        {inv.age_days}d
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-block rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${statusBadge}`}
                        >
                          {inv.status}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        {inv.status === 'paid' ? (
                          <span className="text-slate-400">Settled {inv.paid_at}</span>
                        ) : (
                          <div className="flex items-center gap-1.5">
                            {(['en', 'hi', 'mr'] as LanguageCode[]).map((lang) => {
                              const key = `${inv.id}-${lang}`
                              const isCopied = copiedKey === key
                              return (
                                <button
                                  key={lang}
                                  type="button"
                                  onClick={() => handleCopyReminder(inv, lang)}
                                  className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] font-semibold uppercase transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 ${
                                    lang === inv.preferred_lang
                                      ? 'border-indigo-300 bg-indigo-50 text-indigo-800 hover:bg-indigo-100'
                                      : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                                  }`}
                                >
                                  {isCopied ? (
                                    <Check className="h-3 w-3 text-emerald-600" />
                                  ) : (
                                    <Copy className="h-3 w-3" />
                                  )}
                                  {LANG_BUTTON_LABELS[lang]}
                                </button>
                              )
                            })}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right">
                        {inv.status !== 'paid' && (
                          <button
                            type="button"
                            onClick={() => handleMarkPaid(inv.id)}
                            disabled={markingId === inv.id}
                            className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-2.5 py-1.5 text-[11px] font-semibold text-white transition hover:bg-emerald-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 disabled:opacity-50"
                          >
                            {markingId === inv.id ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <CheckCircle2 className="h-3 w-3" />
                            )}
                            Mark Invoice Paid
                          </button>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  )
}
