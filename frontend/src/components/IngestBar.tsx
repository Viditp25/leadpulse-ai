import { useState, type FormEvent } from 'react'
import { Loader2, MessageSquarePlus, Sparkles } from 'lucide-react'
import type { Channel, Customer } from '../types'

interface IngestBarProps {
  customers: Customer[]
  onIngest: (payload: { customer_id: string; raw_message: string; channel: Channel }) => Promise<void>
}

const DEMO_PRESETS: Array<{
  label: string
  customerId: string
  channel: Channel
  message: string
  pillColor: string
}> = [
  {
    label: 'Clean Pune Order (EN)',
    customerId: 'CUST-01',
    channel: 'email',
    message:
      'Hi Krsna team, we need 500 x BOX-5PLY-M delivered to our Pune Chakan unit this week. Please share the GST Proforma Invoice.',
    pillColor: 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100',
  },
  {
    label: 'Hinglish Discount + IGST Guardrail',
    customerId: 'CUST-02',
    channel: 'whatsapp',
    message:
      'Namaste bhai, humein 100 rolls STR-FILM-500 chahiye Ahmedabad ke liye urgent. 12% discount milega kya? Jaldi quote bhejo.',
    pillColor: 'border-amber-200 bg-amber-50 text-amber-900 hover:bg-amber-100',
  },
  {
    label: 'Marathi Overdue + Missing Spec',
    customerId: 'CUST-03',
    channel: 'whatsapp',
    message:
      'Namaskar, aamchya Nashik export packing sathi corrugated boxes pahijet. Krupaya rate lavkar pathva.',
    pillColor: 'border-rose-200 bg-rose-50 text-rose-800 hover:bg-rose-100',
  },
]

export function IngestBar({ customers, onIngest }: IngestBarProps) {
  const [customerId, setCustomerId] = useState<string>(customers[0]?.id ?? 'CUST-01')
  const [channel, setChannel] = useState<Channel>('whatsapp')
  const [rawMessage, setRawMessage] = useState<string>('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!rawMessage.trim()) return
    setSubmitting(true)
    setError(null)
    try {
      await onIngest({
        customer_id: customerId || customers[0]?.id || 'CUST-01',
        raw_message: rawMessage.trim(),
        channel,
      })
      setRawMessage('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not analyze enquiry. Check backend connection.')
    } finally {
      setSubmitting(false)
    }
  }

  const applyPreset = (preset: (typeof DEMO_PRESETS)[number]) => {
    setCustomerId(preset.customerId)
    setChannel(preset.channel)
    setRawMessage(preset.message)
    setError(null)
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <MessageSquarePlus className="h-4 w-4 text-indigo-700" />
          <h2 className="text-sm font-bold text-slate-900">
            Multilingual Enquiry Ingest (English, Hindi/Hinglish, Marathi)
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-medium text-slate-500">Load preset:</span>
          {DEMO_PRESETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              onClick={() => applyPreset(preset)}
              className={`rounded-full border px-3 py-1 text-xs font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 ${preset.pillColor}`}
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>

      <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-3 lg:grid-cols-12">
        <div className="flex flex-col gap-2 lg:col-span-3">
          <select
            aria-label="Customer account"
            value={customerId}
            onChange={(e) => setCustomerId(e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-100"
          >
            {customers.map((c) => (
              <option key={c.id} value={c.id}>
                {c.company_name} ({c.city}, {c.state_code})
              </option>
            ))}
          </select>

          <select
            aria-label="Enquiry channel"
            value={channel}
            onChange={(e) => setChannel(e.target.value as Channel)}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-100"
          >
            <option value="whatsapp">WhatsApp</option>
            <option value="email">Email</option>
            <option value="web">Web Portal</option>
          </select>
        </div>

        <div className="lg:col-span-7">
          <textarea
            rows={3}
            value={rawMessage}
            onChange={(e) => setRawMessage(e.target.value)}
            placeholder="Paste a customer WhatsApp or email enquiry in English, Hindi/Hinglish, or Marathi..."
            className="h-full w-full resize-none rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-100"
          />
        </div>

        <div className="flex flex-col justify-between lg:col-span-2">
          <button
            type="submit"
            disabled={submitting || !rawMessage.trim()}
            className="inline-flex h-full min-h-[44px] items-center justify-center gap-2 rounded-lg bg-indigo-700 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Analyzing...
              </>
            ) : (
              <>
                <Sparkles className="h-4 w-4" />
                Analyze &amp; Create Lead
              </>
            )}
          </button>
        </div>
      </form>

      {error && (
        <p role="alert" className="mt-2 text-xs font-medium text-rose-700">
          {error}
        </p>
      )}
    </section>
  )
}
