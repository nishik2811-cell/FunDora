import { useState } from 'react'
import { ApiError } from '../api/client'
import { useAgentRun, useResumeReview, useSubmitReview } from '../api/queries'
import type { Grade, Review, Screening } from '../api/types'
import { useI18n } from '../i18n'
import { Button, ErrorNote, fmtDate, inputCls } from './ui'

// Clinicians record the original five-stage ICDR grade even though the model outputs four classes.
type ReviewGrade = Grade | 'severe' | 'pdr' | 'ungradable'
const GRADES: { id: ReviewGrade; label: string }[] = [
  { id: 'no_dr', label: 'No DR' }, { id: 'mild', label: 'Mild' }, { id: 'moderate', label: 'Moderate' },
  { id: 'severe', label: 'Severe' }, { id: 'pdr', label: 'PDR' }, { id: 'ungradable', label: 'Ungradable' },
]
const AI_MATCH: Record<string, ReviewGrade[]> = { no_dr: ['no_dr'], mild: ['mild'], moderate: ['moderate'], severe_pdr: ['severe', 'pdr'] }
const REFERRAL = { none: 'No referral', referred: 'Referred', seen: 'Seen by specialist', declined: 'Patient declined' } as const

function History({ reviews, s }: { reviews: Review[]; s: Screening }) {
  const { t } = useI18n()
  if (!reviews.length) return null
  return (
    <ol className="divide-y divide-rule-2 border-t border-rule-2">
      {[...reviews].reverse().map((r) => (
        <li key={r.id} className="px-5 py-3 text-small">
          <div className="flex justify-between gap-3 text-micro text-ink-2">
            <span>Revision {r.revision} · reviewer {r.reviewer_id.slice(0, 8)}</span>
            <span>{fmtDate(r.created_at)}</span>
          </div>
          <ul className="mt-1.5 space-y-1">
            {r.eye_results.map((er) => {
              const eye = s.eyes.find((e) => e.image_id === er.image_id)
              const ai = eye?.analysis?.grade
              return (
                <li key={er.image_id} className="flex flex-wrap items-center gap-2">
                  <span className="text-ink-2 w-20">{eye ? t.eye[eye.eye] : 'Image'}</span>
                  {er.grade ? <span className="text-small font-semibold">{GRADES.find((g) => g.id === er.grade)?.label ?? er.grade}</span> : <span className="text-micro text-ink-3">No grade recorded</span>}
                  {ai && er.grade && !AI_MATCH[ai]?.includes(er.grade as ReviewGrade) && <span className="text-micro text-g2">corrected · AI said {t.gradeShort[ai]}</span>}
                  {er.comment && <span className="text-ink-2 basis-full pl-22">{er.comment}</span>}
                </li>
              )
            })}
          </ul>
          <p className="mt-1.5"><span className="text-ink-2">Referral:</span> {REFERRAL[r.referral_status]}</p>
          {r.comment && <p className="mt-1 text-ink-2">{r.comment}</p>}
        </li>
      ))}
    </ol>
  )
}

export function ReviewPanel({ s, canReview }: { s: Screening; canReview: boolean }) {
  const { t } = useI18n()
  const submit = useSubmitReview(s.id)
  const resume = useResumeReview(s.id)
  const run = useAgentRun(s.id, false)
  const [draftRevision, setDraftRevision] = useState(s.revision)
  const last = s.reviews.at(-1)
  const [grades, setGrades] = useState<Record<string, ReviewGrade | ''>>(() =>
    Object.fromEntries(s.eyes.map((e) => [e.image_id, (last?.eye_results.find((r) => r.image_id === e.image_id)?.grade as ReviewGrade | undefined)
      ?? (e.analysis?.quality.gradable === false ? 'ungradable' : e.analysis?.grade === 'severe_pdr' ? '' : e.analysis?.grade ?? '')])))
  const [notes, setNotes] = useState<Record<string, string>>({})
  const [referral, setReferral] = useState<keyof typeof REFERRAL>(last?.referral_status ?? 'none')
  const [comment, setComment] = useState('')

  const saved = submit.data && (!last || submit.data.revision >= last.revision) ? submit.data : last
  const needsResume = saved && (resume.isError || run.data?.awaiting_review)
  const stale = s.revision > draftRevision || submit.error instanceof ApiError && submit.error.status === 409
  const missing = s.eyes.filter((e) => !grades[e.image_id])
  return (
    <div>
      {canReview && (
        <form className="px-5 py-4 space-y-4" onSubmit={(ev) => {
          ev.preventDefault()
          submit.mutate({
            expected_revision: draftRevision,
            eye_results: s.eyes.map((e) => ({ image_id: e.image_id, grade: grades[e.image_id] || null, comment: notes[e.image_id] ?? '' })),
            referral_status: referral, comment,
          }, { onSuccess: (review) => {
            setDraftRevision(review.revision)
            setComment('')
            setNotes({})
            resume.mutate(review)
          } })
        }}>
          {s.eyes.map((e) => (
            <fieldset key={e.image_id} className="grid sm:grid-cols-[110px_1fr] gap-x-4 gap-y-2 items-start">
              <legend className="sr-only">{t.eye[e.eye]}</legend>
              <span className="text-small font-semibold pt-2">{t.eye[e.eye]}</span>
              <div className="space-y-2">
                <div className="flex flex-wrap gap-1" role="radiogroup" aria-label={`${t.eye[e.eye]} grade`}>
                  {GRADES.map((g) => (
                    <button type="button" key={g.id} role="radio" aria-checked={grades[e.image_id] === g.id} onClick={() => setGrades((x) => ({ ...x, [e.image_id]: g.id }))}
                      className={`h-8 px-2.5 rounded-sm border text-small ${grades[e.image_id] === g.id ? 'border-ink bg-ink text-white' : 'border-rule hover:border-ink-3'}`}>
                      {g.label}{e.analysis?.grade && AI_MATCH[e.analysis.grade]?.includes(g.id) && <span className="ml-1 text-micro opacity-70">AI</span>}
                    </button>
                  ))}
                </div>
                <input className={inputCls} placeholder="Comment for this eye (optional)" value={notes[e.image_id] ?? ''} maxLength={4000}
                  onChange={(ev) => setNotes((x) => ({ ...x, [e.image_id]: ev.target.value }))} />
              </div>
            </fieldset>
          ))}
          <div className="grid sm:grid-cols-[110px_1fr] gap-x-4 gap-y-2 items-center">
            <label htmlFor="referral" className="text-small font-semibold">Referral</label>
            <select id="referral" className={inputCls} value={referral} onChange={(ev) => setReferral(ev.target.value as keyof typeof REFERRAL)}>
              {Object.entries(REFERRAL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </div>
          <textarea className={`${inputCls} h-20 py-2`} placeholder="Overall note (optional)" value={comment} maxLength={4000} onChange={(ev) => setComment(ev.target.value)} />
          {stale
            ? <p role="alert" className="text-small">This draft is out of date. <button type="button" className="underline" onClick={() => window.location.reload()}>Load the latest review</button> before making changes.</p>
            : submit.error && <ErrorNote error={submit.error} />}
          {needsResume && !resume.isPending && <div className="text-small space-y-2">
            <p role="status">The clinician decision is on file. {resume.isError ? 'Workflow continuation could not be confirmed.' : 'Workflow continuation is pending.'}</p>
            <Button type="button" onClick={() => resume.mutate(saved)}>Continue with saved review</Button>
          </div>}
          <div className="flex items-center gap-3">
            <Button type="submit" busy={submit.isPending} disabled={stale || resume.isPending || !!needsResume || missing.length > 0}>{s.reviews.length ? 'Save new review' : 'Sign off review'}</Button>
            {submit.isSuccess && <span role="status" className="text-small text-g0">Review saved</span>}
            {missing.length > 0 && <span className="text-small text-ink-2">Choose a grade for {missing.map((e) => t.eye[e.eye].toLowerCase()).join(' and ')}.</span>}
          </div>
        </form>
      )}
      <History reviews={s.reviews} s={s} />
      {!canReview && !s.reviews.length && <p className="px-5 py-6 text-small text-ink-2">No clinician review yet.</p>}
    </div>
  )
}
