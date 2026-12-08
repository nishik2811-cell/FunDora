import { useState } from 'react'
import { Link } from 'react-router-dom'
import { usePatients } from '../api/queries'
import { Empty, ErrorNote, fmtDate, inputCls, PageHeader, Sheet, Spinner } from '../components/ui'

export default function Patients() {
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const { data, isLoading, error, refetch } = usePatients(q, page)
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1
  return (
    <div>
      <PageHeader title="Patients" sub="Patients are identified only by the anonymised reference entered at screening." />
      <Sheet>
        <div className="px-5 py-3 border-b border-rule-2">
          <input aria-label="Search patient reference" className={`${inputCls} max-w-xs h-9`} placeholder="Search reference" value={q}
            onChange={(e) => { setQ(e.target.value); setPage(1) }} />
        </div>
        {isLoading ? <Spinner label="Loading patients" /> : error ? <div className="p-5"><ErrorNote error={error} retry={() => refetch()} /></div>
          : data?.items.length ? (
            <ul className="divide-y divide-rule-2">
              {data.items.map((p) => (
                <li key={p.id}>
                  <Link to={`/app/patients/${encodeURIComponent(p.id)}`} className="flex flex-wrap items-center gap-x-6 gap-y-1 px-5 py-3 hover:bg-accent-wash/30">
                    <span className="font-semibold w-40">{p.reference}</span>
                    <span className="text-small text-ink-2 w-32">{p.screenings} screening{p.screenings === 1 ? '' : 's'}</span>
                    <span className="text-small text-ink-2 flex-1">{p.last_screened_at ? `Last ${fmtDate(p.last_screened_at)}` : 'No screenings yet'}</span>
                    <span className="text-micro text-ink-3">{p.last_status ? p.last_status.replaceAll('_', ' ') : 'Not screened'}</span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : <Empty title={q ? 'No patient matches' : 'No patients yet'}>Screenings saved with a patient reference appear here.</Empty>}
        {data && !error && (
          <nav aria-label="Patient pages" className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 border-t border-rule-2 text-small">
            <span aria-live="polite">{data.total} patient{data.total === 1 ? '' : 's'} · Page {page} of {pages}</span>
            <div className="flex gap-2">
              <button disabled={page <= 1} onClick={() => setPage(page - 1)} className="h-8 px-3 rounded-sm border border-rule disabled:opacity-40">Previous</button>
              <button disabled={page >= pages} onClick={() => setPage(page + 1)} className="h-8 px-3 rounded-sm border border-rule disabled:opacity-40">Next</button>
            </div>
          </nav>
        )}
      </Sheet>
    </div>
  )
}
