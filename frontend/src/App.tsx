import { useCallback, useEffect, useState } from 'react'
import { Building2, Check, RefreshCw, ShieldCheck, Wallet } from 'lucide-react'
import { api } from './api'
import { FinanceStrip } from './components/FinanceStrip'
import { IngestBar } from './components/IngestBar'
import { KanbanBoard } from './components/KanbanBoard'
import { QuoteDrawer } from './components/QuoteDrawer'
import { ReceivablesModal } from './components/ReceivablesModal'
import type {
  CatalogSKU,
  Channel,
  Customer,
  FinanceSummary,
  HealthStatus,
  Invoice,
  Lead,
} from './types'

export default function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null)
  const [customers, setCustomers] = useState<Customer[]>([])
  const [catalog, setCatalog] = useState<CatalogSKU[]>([])
  const [leads, setLeads] = useState<Lead[]>([])
  const [invoices, setInvoices] = useState<Invoice[]>([])
  const [finance, setFinance] = useState<FinanceSummary | null>(null)

  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null)
  const [receivablesOpen, setReceivablesOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [syncToast, setSyncToast] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const refreshAll = useCallback(async (isManual = false) => {
    if (isManual) setRefreshing(true)
    try {
      const [h, custs, cat, lds, invs, fin] = await Promise.all([
        api.getHealth(),
        api.getCustomers(),
        api.getCatalog(),
        api.getLeads(),
        api.getInvoices(),
        api.getFinanceSummary(),
      ])
      setHealth(h)
      setCustomers(custs)
      setCatalog(cat)
      setLeads(lds)
      setInvoices(invs)
      setFinance(fin)
      setError(null)
      if (isManual) {
        setSyncToast(true)
        setTimeout(() => setSyncToast(false), 2500)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach backend API')
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    void refreshAll()
  }, [refreshAll])

  const handleIngest = async (payload: {
    customer_id: string
    raw_message: string
    channel: Channel
  }) => {
    const newLead = await api.ingestLead(payload)
    await refreshAll()
    setSelectedLeadId(newLead.id)
  }

  const selectedLead = leads.find((l) => l.id === selectedLeadId) ?? null

  return (
    <div className="flex min-h-screen flex-col overflow-x-hidden bg-slate-50 text-slate-900">
      {/* Top Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex w-full max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-700 text-white shadow-sm">
              <Building2 className="h-5 w-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-base font-bold tracking-tight text-slate-900">
                  LeadPulse AI
                </h1>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-800">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-600" />
                  Pune Seller (State 27)
                </span>
                {health && (
                  <span className="hidden rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700 sm:inline-block">
                    {health.llm_configured ? 'LLM Extraction Active' : 'Offline Rule-Fallback'}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500">
                Multilingual Quote-to-Cash CRM &amp; ERP Copilot for Indian SMEs
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {syncToast && (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-800">
                <Check className="h-3 w-3 text-emerald-700" />
                Synced just now
              </span>
            )}
            <button
              type="button"
              onClick={() => void refreshAll(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 focus-visible:ring-offset-1 disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading || refreshing ? 'animate-spin' : ''}`} />
              Refresh Data
            </button>
            <button
              type="button"
              onClick={() => setReceivablesOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-700 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 focus-visible:ring-offset-1"
            >
              <Wallet className="h-3.5 w-3.5" />
              Open Receivables Ledger
            </button>
          </div>
        </div>
      </header>

      {/* Main Workspace */}
      <main className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col gap-5 px-4 py-5 sm:px-6">
        {error && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-900"
          >
            <span>
              <strong>Backend unavailable:</strong> {error}. Start the FastAPI server on{' '}
              <code className="rounded bg-rose-100 px-1.5 py-0.5 font-mono">http://localhost:8000</code> and retry.
            </span>
            <button
              type="button"
              onClick={() => void refreshAll()}
              className="rounded-md border border-rose-300 bg-white px-2.5 py-1 font-semibold text-rose-800 hover:bg-rose-100"
            >
              Retry Connection
            </button>
          </div>
        )}

        <FinanceStrip
          summary={finance}
          onOpenReceivables={() => setReceivablesOpen(true)}
        />

        <IngestBar customers={customers} onIngest={handleIngest} />

        <KanbanBoard
          leads={leads}
          loading={loading}
          onSelectLead={(lead) => setSelectedLeadId(lead.id)}
        />
      </main>

      {/* Footer */}
      <footer className="border-t border-slate-200 bg-white py-3 text-xs text-slate-600">
        <div className="mx-auto flex w-full max-w-[1440px] flex-wrap items-center justify-between gap-2 px-4 sm:px-6">
          <span className="font-medium text-slate-700">
            Track 2: Software Development &amp; Business Automation
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-700">
            <ShieldCheck className="h-3.5 w-3.5 text-indigo-700" />
            Synthetic / Demo Data
          </span>
        </div>
      </footer>

      {/* Slide-Over Quote Drawer */}
      <QuoteDrawer
        lead={selectedLead}
        catalog={catalog}
        invoices={invoices}
        onClose={() => setSelectedLeadId(null)}
        onRefresh={refreshAll}
      />

      {/* Receivables & Aging Modal */}
      <ReceivablesModal
        open={receivablesOpen}
        invoices={invoices}
        onClose={() => setReceivablesOpen(false)}
        onRefresh={refreshAll}
      />
    </div>
  )
}
