import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useAnalytics } from '../api/queries'
import type { Grade } from '../api/types'
import { Empty, ErrorNote, PageHeader, Sheet, SheetHeader, Spinner } from '../components/ui'
import { useI18n } from '../i18n'
import { humanize } from './Results'

const RANGES = [
  { id: '7', label: 'Last 7 days', days: 7 },
  { id: '30', label: 'Last 30 days', days: 30 },
  { id: '90', label: 'Last 90 days', days: 90 },
  { id: 'all', label: 'All time', days: 0 },
]
const GRADE_FILL: Record<Grade, string> = { no_dr: '#2f7d5b', mild: '#7f8a1e', moderate: '#b7790a', severe_pdr: '#b8400e' }

function HBars({ rows, total }: { rows: { label: string; n: number; color?: string }[]; total: number }) {
  if (!total) return <p className="text-small text-ink-2 py-4">No data in this period.</p>
  return (
    <dl className="space-y-3">
      {rows.map((r) => (
        <div key={r.label}>
          <div className="flex justify-between text-small"><dt>{r.label}</dt><dd className="tabular-nums">{r.n}</dd></div>
          <div className="h-2 mt-1 rounded-sm bg-rule-2 overflow-hidden">
            <div className="h-full rounded-sm" style={{ width: `${(r.n / total) * 100}%`, background: r.color ?? 'var(--color-accent)' }} />
          </div>
        </div>
      ))}
    </dl>
  )
}

export default function Analytics() {
  const { t } = useI18n()
  const [range, setRange] = useState('30')
  const { from } = useMemo(() => {
    const d = RANGES.find((r) => r.id === range)!.days
    return { from: d ? new Date(Date.now() - d * 864e5).toISOString() : undefined }
  }, [range])
  const { data: a, isLoading, error, refetch } = useAnalytics(from)

  const days = useMemo(() => Object.entries(a?.by_day ?? {}).map(([day, n]) => ({ day, n })), [a])
  const grades = (['no_dr', 'mild', 'moderate', 'severe_pdr'] as Grade[]).map((g) => ({ label: t.gradeShort[g], n: a?.by_grade[g] ?? 0, color: GRADE_FILL[g] }))
  const graded = grades.reduce((x, g) => x + g.n, 0)
  const referrals = Object.entries(a?.by_referral ?? {}).map(([k, n]) => ({ label: humanize(k), n }))
  const reviews = Object.entries(a?.by_review ?? {}).map(([k, n]) => ({ label: humanize(k), n }))

  return (
    <div>
      <PageHeader title={t.nav.analytics} sub="Counts from recorded screenings only. Demonstration and test records are excluded by the server."
        actions={<select aria-label="Period" value={range} onChange={(e) => setRange(e.target.value)} className="h-10 px-3 rounded-sm border border-rule bg-sheet text-small">
          {RANGES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
        </select>} />
      {isLoading ? <Spinner label="Loading analytics" /> : error ? <ErrorNote error={error} retry={() => refetch()} /> : !a?.screenings ? (
        <Sheet><Empty title="No screenings in this period">Choose a longer period, or run a screening to start collecting figures.</Empty></Sheet>
      ) : (
        <div className="space-y-6">
          <dl className="grid grid-cols-2 lg:grid-cols-4 gap-px bg-rule-2 border border-rule rounded-md overflow-hidden">
            {[
              ['Screenings', a.screenings], ['Images', a.images],
              ['Ungradable images', `${a.ungradable_images} (${a.images ? Math.round((a.ungradable_images / a.images) * 100) : 0}%)`],
              ['Awaiting review', a.by_review.pending ?? 0],
            ].map(([l, v]) => (
              <div key={l} className="bg-sheet px-5 py-4"><dt className="text-small text-ink-2">{l}</dt><dd className="text-h1 mt-1 tabular-nums">{v}</dd></div>
            ))}
          </dl>
          <Sheet>
            <SheetHeader title="Screenings per day" />
            <div className="h-64 px-2 py-4">
              <ResponsiveContainer>
                <BarChart data={days} margin={{ left: 0, right: 16, top: 4, bottom: 0 }}>
                  <CartesianGrid vertical={false} stroke="#e3e8e6" />
                  <XAxis dataKey="day" tickLine={false} axisLine={{ stroke: '#d3dbd8' }} tick={{ fontSize: 12, fill: '#4f6169' }}
                    tickFormatter={(d) => new Date(d).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })} />
                  <YAxis allowDecimals={false} tickLine={false} axisLine={false} width={32} tick={{ fontSize: 12, fill: '#4f6169' }} />
                  <Tooltip cursor={{ fill: '#dcefea' }} contentStyle={{ borderRadius: 6, border: '1px solid #d3dbd8', fontSize: 13 }}
                    labelFormatter={(d) => new Date(String(d)).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })} formatter={(v) => [v, 'Screenings']} />
                  <Bar dataKey="n" fill="#0b7a68" radius={[2, 2, 0, 0]} maxBarSize={28} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Sheet>
          <div className="grid lg:grid-cols-3 gap-6">
            <Sheet><SheetHeader title="Model grade" sub="Per graded image" /><div className="px-5 py-4"><HBars rows={grades} total={graded} /></div></Sheet>
            <Sheet><SheetHeader title="Recommendation" sub="Per screening, from triage rules" /><div className="px-5 py-4"><HBars rows={referrals} total={referrals.reduce((x, r) => x + r.n, 0)} /></div></Sheet>
            <Sheet><SheetHeader title="Review status" sub="Per screening" /><div className="px-5 py-4"><HBars rows={reviews} total={reviews.reduce((x, r) => x + r.n, 0)} /></div></Sheet>
          </div>
        </div>
      )}
    </div>
  )
}
