import { AlertTriangle, ArrowUpRight, Clock, IndianRupee, TrendingUp } from 'lucide-react'
import { formatINR } from '../api'
import type { FinanceSummary } from '../types'

interface FinanceStripProps {
  summary: FinanceSummary | null
  onOpenReceivables: () => void
}

export function FinanceStrip({ summary, onOpenReceivables }: FinanceStripProps) {
  if (!summary) {
    return (
      <section aria-label="Receivables summary loading" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {Array.from({ length: 5 }).map((_, idx) => (
          <div
            key={idx}
            className="h-[104px] animate-pulse rounded-xl border border-slate-200 bg-white p-4"
          />
        ))}
      </section>
    )
  }

  const cards = [
    {
      label: 'Total Unpaid AR',
      value: formatINR(summary.total_unpaid_ar),
      sub: `Est. DSO: ${summary.dso_estimate_days} days`,
      icon: IndianRupee,
      accent: 'text-indigo-700 bg-indigo-50 border-indigo-200',
      borderAccent: 'border-slate-200',
      clickable: true,
    },
    {
      label: '0–30 Days Current',
      value: formatINR(summary.bucket_0_30),
      sub: 'Within credit window',
      icon: Clock,
      accent: 'text-emerald-700 bg-emerald-50 border-emerald-200',
      borderAccent: 'border-slate-200',
      clickable: true,
    },
    {
      label: '31–60 Days Aging',
      value: formatINR(summary.bucket_31_60),
      sub: 'Reminder follow-up due',
      icon: Clock,
      accent: 'text-amber-800 bg-amber-50 border-amber-200',
      borderAccent: 'border-slate-200',
      clickable: true,
    },
    {
      label: '60+ Days Overdue Risk',
      value: formatINR(summary.bucket_60_plus),
      sub: `${summary.overdue_reminders.length} overdue invoice(s)`,
      icon: AlertTriangle,
      accent: 'text-rose-700 bg-rose-50 border-rose-200',
      borderAccent: summary.bucket_60_plus > 0 ? 'border-rose-200' : 'border-slate-200',
      clickable: true,
    },
    {
      label: 'Weighted 30d Cash Inflow',
      value: formatINR(summary.weighted_30d_cash_inflow),
      sub: '50% Sent + 90% Invoiced − 60d+ Risk',
      icon: TrendingUp,
      accent: 'text-indigo-800 bg-indigo-50 border-indigo-200',
      borderAccent: 'border-indigo-200',
      clickable: false,
    },
  ]

  return (
    <section aria-label="Receivables and Cashflow Overview" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
      {cards.map((card) => {
        const Icon = card.icon
        const baseClasses = `flex flex-col justify-between rounded-xl border ${card.borderAccent} bg-white p-4 text-left shadow-sm`
        if (!card.clickable) {
          return (
            <div key={card.label} className={baseClasses}>
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-600">{card.label}</span>
                <span className={`rounded-lg border p-1.5 ${card.accent}`}>
                  <Icon className="h-4 w-4" />
                </span>
              </div>
              <div className="mt-2.5 text-xl font-bold tracking-tight text-slate-900 tabular-nums">
                {card.value}
              </div>
              <p className="mt-1 text-xs text-slate-500 tabular-nums">{card.sub}</p>
            </div>
          )
        }

        return (
          <button
            key={card.label}
            type="button"
            onClick={onOpenReceivables}
            className={`${baseClasses} group cursor-pointer transition hover:border-indigo-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 focus-visible:ring-offset-1`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-slate-600">{card.label}</span>
              <span className={`inline-flex items-center gap-1 rounded-lg border p-1.5 ${card.accent}`}>
                <Icon className="h-4 w-4" />
                <ArrowUpRight className="h-3 w-3 opacity-60 transition group-hover:opacity-100" />
              </span>
            </div>
            <div className="mt-2.5 text-xl font-bold tracking-tight text-slate-900 tabular-nums">
              {card.value}
            </div>
            <p className="mt-1 text-xs text-slate-500 tabular-nums">{card.sub}</p>
          </button>
        )
      })}
    </section>
  )
}
