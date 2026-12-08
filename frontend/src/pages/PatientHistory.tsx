// One patient's screenings over time, per eye, with a before/after comparison of any two visits.
// This shows recorded results only; it does not predict progression.
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { usePatientHistory } from '../api/queries'
import type { Eye, EyeResult, Grade, Screening } from '../api/types'
import { Empty, ErrorNote, fmtDate, GradeChip, gradeColor, PageHeader, Sheet, SheetHeader, Spinner } from '../components/ui'
import { useI18n } from '../i18n'
import { eyeGrade } from './Results'

const RANK: Record<string, number> = { no_dr: 0, mild: 1, moderate: 2, severe_pdr: 3 }

/** Clinician grade wins over the model's when a review exists. */
function recorded(s: Screening, e: EyeResult): { grade: Grade | 'ungradable' | 'pending'; source: 'clinician' | 'model' } {
  const r = s.reviews.at(-1)?.eye_results.find((x) => x.image_id === e.image_id)?.grade
  if (r) {
    const g = r === 'severe' || r === 'pdr' ? 'severe_pdr' : r
    return { grade: g as Grade | 'ungradable', source: 'clinician' }
  }
  return { grade: eyeGrade(e), source: 'model' }
}

function Timeline({ items, eye }: { items: Screening[]; eye: Eye }) {
  const { t } = useI18n()
  const points = items.flatMap((s) => s.eyes.filter((e) => e.eye === eye).map((e) => ({ s, e, ...recorded(s, e) }))).reverse()
  if (!points.length) return <p className="text-small text-ink-3 py-2">No {t.eye[eye].toLowerCase()} images.</p>
  return (
    <ol className="flex items-end gap-1 overflow-x-auto pb-1" aria-label={`${t.eye[eye]} grades over time`}>
      {points.map(({ s, e, grade, source }) => (
        <li key={e.image_id} className="shrink-0 w-20 text-center">
          <Link to={`/app/screenings/${s.id}`} className="block group">
            <div className="h-16 flex items-end justify-center">
              <div className={`w-8 rounded-t-[2px] ${gradeColor[grade].bar} ${source === 'model' ? 'opacity-60' : ''}`} style={{ height: `${grade in RANK ? 14 + RANK[grade] * 16 : 8}px` }} />
            </div>
            <div className="border-t-2 border-ink pt-1 text-micro text-ink-2 group-hover:text-ink">{new Date(s.created_at).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: '2-digit' })}</div>
            <div className="text-micro text-ink-3">{source === 'clinician' ? 'reviewed' : 'AI'}</div>
          </Link>
        </li>
      ))}
    </ol>
  )
}

export default function PatientHistory() {
  const { id = '' } = useParams()
  const { t } = useI18n()
  const { data, isLoading, error, refetch } = usePatientHistory(id)
  const items = data?.items ?? []
  const [eye, setEye] = useState<Eye>('right')
  const withEye = useMemo(() => items.filter((s) => s.eyes.some((e) => e.eye === eye && e.status === 'completed')), [items, eye])
  const [a, setA] = useState<string>('')
  const [b, setB] = useState<string>('')
  const before = withEye.find((s) => s.id === a) ?? withEye[1]
  const after = withEye.find((s) => s.id === b) ?? withEye[0]
  const [split, setSplit] = useState(50)

  if (isLoading) return <Spinner label="Loading history" />
  if (error) return <ErrorNote error={error} retry={() => refetch()} />
  const ref = items[0]?.patient_ref ?? 'Patient'
  const img = (s?: Screening) => s?.eyes.find((e) => e.eye === eye)

  return (
    <div>
      <PageHeader title={`Patient ${ref}`} sub={`${items.length} screening${items.length === 1 ? '' : 's'} recorded. Grades shown are the clinician’s where reviewed, otherwise the model’s.`} />
      {!items.length ? <Empty title="No screenings for this patient" /> : (
        <div className="space-y-6">
          <Sheet>
            <SheetHeader title="Grade over time" sub="Darker bars are clinician-reviewed grades; lighter bars are model grades not yet reviewed." />
            <div className="grid md:grid-cols-2 gap-6 px-5 py-4">
              {(['right', 'left'] as const).map((e) => (
                <div key={e}><p className="text-small font-semibold mb-2">{t.eye[e]}</p><Timeline items={items} eye={e} /></div>
              ))}
            </div>
          </Sheet>

          <Sheet>
            <SheetHeader title="Compare two visits" sub="Drag the divider to compare the same eye on different dates."
              aside={<div role="tablist" className="inline-flex rounded-sm bg-rule-2 p-0.5">
                {(['right', 'left'] as const).map((e) => (
                  <button key={e} role="tab" aria-selected={eye === e} onClick={() => setEye(e)} className={`h-8 px-3 rounded-[2px] text-small ${eye === e ? 'bg-sheet font-semibold' : 'text-ink-2'}`}>{t.eye[e]}</button>
                ))}
              </div>} />
            {withEye.length < 2 ? (
              <p className="px-5 py-6 text-small text-ink-2">Comparison needs at least two completed screenings of the {t.eye[eye].toLowerCase()}.</p>
            ) : (
              <div className="p-5 grid lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-6 items-start">
                <div className="relative bg-pane rounded-md overflow-hidden aspect-square select-none">
                  <img src={img(after)?.original_url} alt={`${t.eye[eye]} on ${fmtDate(after!.created_at)}`} className="absolute inset-0 size-full object-contain" />
                  <div className="absolute inset-0 overflow-hidden" style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }}>
                    <img src={img(before)?.original_url} alt={`${t.eye[eye]} on ${fmtDate(before!.created_at)}`} className="absolute inset-0 size-full object-contain" />
                  </div>
                  <div className="absolute top-0 bottom-0 w-0.5 bg-white/80" style={{ left: `${split}%` }} aria-hidden />
                  <span className="absolute left-3 top-3 text-micro text-pane-ink bg-pane/80 px-2 py-0.5 rounded-sm">Earlier</span>
                  <span className="absolute right-3 top-3 text-micro text-pane-ink bg-pane/80 px-2 py-0.5 rounded-sm">Later</span>
                  <input type="range" min={0} max={100} value={split} onChange={(e) => setSplit(+e.target.value)} aria-label="Comparison divider"
                    className="absolute bottom-3 left-1/2 -translate-x-1/2 w-2/3 accent-white" />
                </div>
                <div className="space-y-4">
                  {([['Earlier', before, setA], ['Later', after, setB]] as const).map(([label, s, set]) => (
                    <div key={label}>
                      <label className="text-small font-semibold block mb-1.5">{label} visit</label>
                      <select className="w-full h-10 px-3 rounded-sm border border-rule bg-sheet" value={s?.id} onChange={(e) => set(e.target.value)}>
                        {withEye.map((x) => <option key={x.id} value={x.id}>{fmtDate(x.created_at)}</option>)}
                      </select>
                      {s && img(s) && (() => {
                        const r = recorded(s, img(s)!)
                        return <p className="mt-2 flex items-center gap-2 text-small"><GradeChip grade={r.grade} size="sm" /><span className="text-ink-3">{r.source === 'clinician' ? 'clinician-reviewed' : 'model, not yet reviewed'}</span></p>
                      })()}
                    </div>
                  ))}
                  <p className="text-micro text-ink-3">Shows recorded grades only. FunDora does not predict how the disease will progress.</p>
                </div>
              </div>
            )}
          </Sheet>
        </div>
      )}
    </div>
  )
}
