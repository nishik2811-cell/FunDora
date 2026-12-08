import { useState } from 'react'
import { useScreenings } from '../api/queries'
import { ScreeningTable } from '../components/ScreeningTable'
import { Empty, ErrorNote, inputCls, PageHeader, Sheet, Spinner } from '../components/ui'
import { useI18n } from '../i18n'

const FILTERS = [
  { id: 'pending', label: 'Awaiting review' },
  { id: 'reviewed', label: 'Reviewed' },
  { id: '', label: 'All' },
]

export default function ReviewQueue() {
  const { t } = useI18n()
  const [review, setReview] = useState('pending')
  const [grade, setGrade] = useState('')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const { data, isLoading, error, refetch } = useScreenings({ review_status: review, grade, q, page, page_size: 25 })
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1
  return (
    <div>
      <PageHeader title={t.nav.review} sub="Screenings the triage rules sent to a clinician: referable, uncertain, ungradable or failed. Newest first." />
      <Sheet>
        <div className="flex flex-wrap items-center gap-3 px-5 py-3 border-b border-rule-2">
          <div role="tablist" className="inline-flex rounded-sm bg-rule-2 p-0.5">
            {FILTERS.map((f) => (
              <button key={f.id} role="tab" aria-selected={review === f.id} onClick={() => { setReview(f.id); setPage(1) }}
                className={`h-8 px-3 rounded-[2px] text-small ${review === f.id ? 'bg-sheet font-semibold shadow-sm' : 'text-ink-2'}`}>{f.label}</button>
            ))}
          </div>
          <select aria-label="Grade" className={`${inputCls} w-auto h-9`} value={grade} onChange={(e) => { setGrade(e.target.value); setPage(1) }}>
            <option value="">Any grade</option>
            {(['no_dr', 'mild', 'moderate', 'severe_pdr'] as const).map((g) => <option key={g} value={g}>{t.gradeShort[g]}</option>)}
          </select>
          <input aria-label="Search patient reference" className={`${inputCls} w-56 h-9`} placeholder="Patient reference" value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
          {data && <span className="ml-auto text-small text-ink-2">{data.total} screening{data.total === 1 ? '' : 's'}</span>}
        </div>
        {isLoading ? <Spinner label="Loading queue" /> : error ? <div className="p-5"><ErrorNote error={error} retry={() => refetch()} /></div>
          : data?.items.length ? <ScreeningTable items={data.items} />
          : <Empty title={review === 'pending' ? 'The queue is clear' : 'No screenings match'}>{review === 'pending' ? 'New flagged cases appear here automatically.' : 'Try a different filter.'}</Empty>}
        {pages > 1 && (
          <nav aria-label="Pages" className="flex items-center justify-end gap-2 px-5 py-3 border-t border-rule-2 text-small">
            <button disabled={page <= 1} onClick={() => setPage(page - 1)} className="h-8 px-3 rounded-sm border border-rule disabled:opacity-40">Previous</button>
            <span>Page {page} of {pages}</span>
            <button disabled={page >= pages} onClick={() => setPage(page + 1)} className="h-8 px-3 rounded-sm border border-rule disabled:opacity-40">Next</button>
          </nav>
        )}
      </Sheet>
    </div>
  )
}
