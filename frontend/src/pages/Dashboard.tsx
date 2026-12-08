import { Layers3, ScanEye } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAnalytics, useModel, useScreenings } from '../api/queries'
import type { Grade } from '../api/types'
import { ScreeningTable } from '../components/ScreeningTable'
import { ButtonLink, Empty, ErrorNote, gradeColor, PageHeader, Sheet, SheetHeader, Spinner } from '../components/ui'
import { useI18n } from '../i18n'

const ORDER: Grade[] = ['no_dr', 'mild', 'moderate', 'severe_pdr']

function Distribution({ byGrade, ungradable }: { byGrade: Partial<Record<Grade, number>>; ungradable: number }) {
  const { t } = useI18n()
  const rows = [...ORDER.map((g) => ({ key: g as Grade | 'ungradable', label: t.gradeShort[g], n: byGrade[g] ?? 0 })), { key: 'ungradable' as const, label: 'Ungradable', n: ungradable }]
  const total = rows.reduce((a, r) => a + r.n, 0)
  if (!total) return <p className="px-5 py-6 text-small text-ink-2">No graded images yet.</p>
  return (
    <div className="px-5 py-4">
      <div className="flex h-3 rounded-sm overflow-hidden" aria-hidden>
        {rows.filter((r) => r.n).map((r) => <div key={r.key} className={gradeColor[r.key].bar} style={{ width: `${(r.n / total) * 100}%` }} />)}
      </div>
      <dl className="mt-4 space-y-2">
        {rows.map((r) => (
          <div key={r.key} className="flex items-center justify-between text-small">
            <dt className="flex items-center gap-2"><span className={`size-2.5 rounded-[2px] ${gradeColor[r.key].bar}`} />{r.label}</dt>
            <dd className="tabular-nums">{r.n} <span className="text-ink-3">({Math.round((r.n / total) * 100)}%)</span></dd>
          </div>
        ))}
      </dl>
      <p className="text-micro text-ink-3 mt-3">Counted per image from the model’s grade (before clinician review). Ungradable images have no grade.</p>
    </div>
  )
}

export default function Dashboard() {
  const { data: model } = useModel()
  const recent = useScreenings({ page_size: 8 })
  const pending = useScreenings({ review_status: 'pending', page_size: 5 })
  const stats = useAnalytics()
  const s = stats.data

  const figures = s ? [
    { label: 'Screenings', value: s.screenings },
    { label: 'Images analysed', value: s.images },
    { label: 'Awaiting review', value: s.by_review.pending ?? 0, to: '/app/review' },
    { label: 'Ungradable images', value: s.ungradable_images },
  ] : []

  return (
    <div>
      <PageHeader title="Overview"
        sub="Today’s screening activity and the cases waiting on a clinician."
        actions={<>
          <ButtonLink to="/app/batch" variant="secondary" icon={<Layers3 className="size-4" />}>Batch upload</ButtonLink>
          <ButtonLink to="/app/screen" icon={<ScanEye className="size-4" />}>New screening</ButtonLink>
        </>} />

      {model && !model.ready && (
        <div role="status" className="mb-6 rounded-md border border-g2/40 bg-g2-wash/60 px-5 py-3 text-small">
          <span className="font-semibold">The screening model is not loaded.</span> Uploads are refused until it is; nothing is graded without the real model. {model.reason}
        </div>
      )}

      {stats.error ? <ErrorNote error={stats.error} retry={() => stats.refetch()} /> : (
        <dl className="grid grid-cols-2 lg:grid-cols-4 border border-rule rounded-md bg-sheet divide-x divide-rule-2 mb-6 [&>*:nth-child(3)]:border-l-0 lg:[&>*:nth-child(3)]:border-l">
          {(s ? figures : Array.from({ length: 4 }, (_, i) => ({ label: '…', value: '', key: i }))).map((f, i) => (
            <div key={i} className={`px-5 py-4 ${i >= 2 ? 'border-t border-rule-2 lg:border-t-0' : ''}`}>
              <dt className="text-small text-ink-2">{f.label}</dt>
              <dd className="text-h1 mt-1 tabular-nums">
                {'to' in f && f.to ? <Link to={f.to} className="hover:underline underline-offset-4">{f.value}</Link> : f.value}
              </dd>
            </div>
          ))}
        </dl>
      )}

      <div className="grid 2xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] gap-6 items-start">
        <div className="space-y-6">
          <Sheet>
            <SheetHeader title="Waiting for review" aside={<Link to="/app/review" className="text-small text-accent-ink hover:underline">Open queue</Link>} />
            {pending.isLoading ? <Spinner label="Loading" /> : pending.error ? <div className="p-5"><ErrorNote error={pending.error} /></div>
              : pending.data?.items.length ? <ScreeningTable items={pending.data.items} />
              : <Empty title="Nothing waiting">Flagged, uncertain and ungradable screenings will appear here.</Empty>}
          </Sheet>
          <Sheet>
            <SheetHeader title="Recent screenings" aside={<Link to="/app/patients" className="text-small text-accent-ink hover:underline">All patients</Link>} />
            {recent.isLoading ? <Spinner label="Loading" /> : recent.error ? <div className="p-5"><ErrorNote error={recent.error} /></div>
              : recent.data?.items.length ? <ScreeningTable items={recent.data.items} />
              : <Empty title="No screenings yet" action={<ButtonLink to="/app/screen">Screen the first patient</ButtonLink>}>Results appear here as soon as images are analysed.</Empty>}
          </Sheet>
        </div>
        <Sheet>
          <SheetHeader title="Severity found" sub="All screenings to date" />
          {s ? <Distribution byGrade={s.by_grade} ungradable={s.ungradable_images} /> : <Spinner label="Loading" />}
        </Sheet>
      </div>
    </div>
  )
}
