import { AlertCircle, ArrowLeft, Check, Clock, Download, FileWarning, MessageSquareText, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMe, useScreening } from '../api/queries'
import type { Analysis, EyeResult, Grade, Screening } from '../api/types'
import { AgentTimeline } from '../components/AgentTimeline'
import { Copilot } from '../components/Copilot'
import { FundusViewer } from '../components/FundusViewer'
import { GradingRuler } from '../components/GradingRuler'
import { ReviewPanel } from '../components/ReviewPanel'
import { Button, ErrorNote, fmtDate, GradeChip, pct, Sheet, SheetHeader, Spinner, StatusTag } from '../components/ui'
import { useI18n } from '../i18n'

const RANK: Record<Grade, number> = { no_dr: 0, mild: 1, moderate: 2, severe_pdr: 3 }
export const humanize = (s: string) => s.replace(/[_-]+/g, ' ').replace(/^\w/, (c) => c.toUpperCase())

/** Ophthalmic convention: right eye (OD) is shown first, on the left. */
const sortEyes = (eyes: EyeResult[]) => [...eyes].sort((a, b) => ['right', 'left', 'unknown'].indexOf(a.eye) - ['right', 'left', 'unknown'].indexOf(b.eye))

export function eyeGrade(e: EyeResult): Grade | 'ungradable' | 'pending' {
  if (e.status !== 'completed' || !e.analysis) return 'pending'
  return e.analysis.quality.gradable && e.analysis.grade ? e.analysis.grade : 'ungradable'
}

export function worstGrade(s: Screening): Grade | 'ungradable' | 'pending' {
  const gs = s.eyes.map(eyeGrade)
  const graded = gs.filter((g): g is Grade => g in RANK)
  if (graded.length) return graded.reduce((a, b) => (RANK[b] > RANK[a] ? b : a))
  return gs.includes('pending') ? 'pending' : 'ungradable'
}

function QualityBlock({ a }: { a: Analysis }) {
  const { t } = useI18n()
  const q = a.quality
  return (
    <div className={`rounded-md border px-4 py-3 ${q.gradable ? 'border-rule-2' : 'border-g2/40 bg-g2-wash/50'}`}>
      <div className="flex items-center justify-between gap-3">
        <span className="text-small font-semibold">Image quality</span>
        {q.gradable ? <StatusTag tone="ok"><Check className="size-3" />Gradable</StatusTag> : <StatusTag tone="warn">Not gradable</StatusTag>}
      </div>
      {q.issues.length > 0 && (
        <ul className="mt-2 space-y-1 text-small text-ink-2">{q.issues.map((i) => <li key={i}>{t.issues[i]}</li>)}</ul>
      )}
      <p className="mt-2 text-micro text-ink-3">
        {q.score != null ? <>Quality model score {pct(q.score)} · </> : null}
        Sharpness {q.measurements.sharpness?.toFixed(0)} · brightness {q.measurements.brightness?.toFixed(0)}
      </p>
    </div>
  )
}

function EyePanel({ e }: { e: EyeResult }) {
  const { t, lang } = useI18n()
  const a = e.analysis

  if (e.status === 'queued' || e.status === 'processing') {
    return (
      <div className="grid lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] gap-6">
        <div className="bg-pane rounded-md aspect-square grid place-items-center">
          <img src={e.original_url} alt="" className="size-full object-contain opacity-60 rounded-md" />
        </div>
        <Spinner label={e.status === 'queued' ? 'Waiting for analysis' : 'Analysing: quality check, grading, explanation'} />
      </div>
    )
  }
  if (e.status === 'failed' || !a) {
    return (
      <div className="grid lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] gap-6 items-start">
        <FundusViewer original={e.original_url} cam={null} alt={`${t.eye[e.eye]} fundus photograph`} />
        <div className="rounded-md border border-danger/30 bg-danger-wash p-5">
          <p className="flex items-center gap-2 font-semibold text-danger"><FileWarning className="size-5" />Analysis did not complete</p>
          <p className="text-small mt-2">{e.error?.message ?? 'The image could not be processed.'}</p>
          <p className="text-small text-ink-2 mt-2">
            {e.error?.code === 'model_unavailable'
              ? 'The screening model is not loaded on the server. This is a system problem, not a problem with the photo.'
              : 'No result was recorded for this eye. Submit the image again or contact support.'}
          </p>
        </div>
      </div>
    )
  }

  const gradable = a.quality.gradable && a.grade && a.grade_probs
  return (
    <div className="grid lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] gap-6 items-start">
      <FundusViewer original={e.original_url} cam={e.cam_url} alt={`${t.eye[e.eye]} fundus photograph`}
        camTarget={a.cam_target ? (a.cam_target === 'referable' ? 'referable-DR' : t.gradeShort[a.cam_target as Grade]?.toLowerCase() ?? a.cam_target) : null}
        camNote={gradable ? a.cam_unavailable_reason ?? 'No heatmap was generated for this image.' : 'No heatmap: the image was not graded.'} />

      <div className="space-y-5">
        {gradable ? (
          <>
            <div>
              <p className="text-small text-ink-2">{t.aiResult}</p>
              <h3 className="text-h1 mt-1">{t.grade[a.grade!]}</h3>
              <div className="flex flex-wrap gap-2 mt-3">
                <StatusTag tone={a.uncertainty === 'low' ? 'ok' : 'warn'}>{t.uncertainty[a.uncertainty ?? 'high']}</StatusTag>
                {a.referable_dr != null && (a.referable_dr
                  ? <StatusTag tone="warn">Referable DR suspected</StatusTag>
                  : <StatusTag tone="ok">Not referable</StatusTag>)}
                {a.needs_review && <StatusTag tone="accent">Clinician review needed</StatusTag>}
              </div>
              <p className="text-ink-2 mt-3 max-w-[60ch]">{t.gradeExplain[a.grade!]}</p>
              {lang === 'hi' && <p className="text-micro text-ink-3 mt-1">{t.clinicalNote}</p>}
            </div>

            <GradingRuler probs={a.grade_probs!} grade={a.grade!} />

            {a.uncertainty !== 'low' && a.uncertainty_reasons.length > 0 && (
              <div className="flex gap-3 rounded-md bg-g2-wash/60 px-4 py-3 text-small">
                <AlertCircle className="size-4 mt-0.5 text-g2 shrink-0" aria-hidden />
                <div>
                  <p className="font-semibold">Why this result is uncertain</p>
                  <ul className="mt-1 text-ink-2 list-disc pl-4">{a.uncertainty_reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                </div>
              </div>
            )}

            <dl className="grid grid-cols-2 gap-px rounded-md overflow-hidden border border-rule-2 bg-rule-2 text-small">
              <div className="bg-sheet px-4 py-3">
                <dt className="text-ink-2">Referable-DR score</dt>
                <dd className="text-h2 mt-0.5">{pct(a.referable_prob)}</dd>
                {a.referable_threshold != null && <dd className="text-micro text-ink-3">flag at ≥ {pct(a.referable_threshold)}</dd>}
              </div>
              <div className="bg-sheet px-4 py-3">
                <dt className="text-ink-2">Macular oedema score</dt>
                <dd className="text-h2 mt-0.5">{pct(a.dme_prob)}</dd>
                <dd className="text-micro text-ink-3">{a.dme == null ? 'Not assessed' : a.dme ? 'Signs suspected' : 'Not suspected'}{a.dme_threshold != null && ` · flag at ≥ ${pct(a.dme_threshold)}`}</dd>
              </div>
            </dl>
            <p className="text-micro text-ink-3 -mt-2">
              Scores are model outputs on a 0–100% scale, not the probability that the result is correct. See the Model page for validation figures.
            </p>
          </>
        ) : (
          <div>
            <p className="text-small text-ink-2">{t.aiResult}</p>
            <h3 className="text-h1 mt-1">{t.ungradable}</h3>
            <p className="text-ink-2 mt-3">No severity grade is given for an image that cannot be assessed reliably.</p>
            <div className="mt-4 flex gap-3 rounded-md border border-accent/30 bg-accent-wash/50 px-4 py-3 text-small">
              <RotateCcw className="size-4 mt-0.5 text-accent-ink shrink-0" aria-hidden />
              <p>{t.recapture}</p>
            </div>
          </div>
        )}
        <QualityBlock a={a} />
        <p className="text-micro text-ink-3">Model <span className="font-mono">{a.model_version}</span> · pipeline <span className="font-mono">{a.pipeline_version ?? 'version unrecorded'}</span> · preprocessing <span className="font-mono">{a.preprocess_version}</span></p>
      </div>
    </div>
  )
}

function Summary({ s }: { s: Screening }) {
  const worst = worstGrade(s)
  const r = s.referral
  return (
    <Sheet className="px-5 py-4 grid gap-4 sm:grid-cols-3">
      <div>
        <p className="text-small text-ink-2">Worse eye</p>
        <div className="mt-1.5"><GradeChip grade={worst} /></div>
      </div>
      <div>
        <p className="text-small text-ink-2">Screening recommendation</p>
        {r ? (
          <>
            <p className="font-semibold mt-1">{humanize(r.category)}</p>
            {r.reason_codes.length > 0 && <p className="text-micro text-ink-2 mt-0.5">{r.reason_codes.map(humanize).join('; ')}</p>}
            <p className="text-micro text-ink-3 mt-0.5">Rule {r.rule_id} v{r.rule_version}</p>
          </>
        ) : (
          <p className="text-small mt-1">{s.status === 'completed' || s.status === 'partially_failed' ? 'No automated recommendation. A clinician decides.' : 'Pending analysis'}</p>
        )}
      </div>
      <div>
        <p className="text-small text-ink-2">Clinician review</p>
        <p className="mt-1.5">
          {s.review_status === 'reviewed' ? <StatusTag tone="ok"><Check className="size-3" />Reviewed</StatusTag>
            : s.review_status === 'pending' ? <StatusTag tone="warn"><Clock className="size-3" />Awaiting review</StatusTag>
            : <StatusTag>Not required</StatusTag>}
        </p>
      </div>
    </Sheet>
  )
}

export default function Results() {
  const { id = '' } = useParams()
  const { t } = useI18n()
  const { data: s, error, isLoading, refetch } = useScreening(id)
  const { data: me } = useMe()
  const [active, setActive] = useState(0)
  const [copilot, setCopilot] = useState(false)

  if (isLoading) return <Spinner label="Loading screening" />
  if (error || !s) return <ErrorNote error={error} retry={() => refetch()} />

  const eyes = sortEyes(s.eyes)
  const e = eyes[Math.min(active, eyes.length - 1)]
  const done = s.status !== 'queued' && s.status !== 'processing'
  const canReview = me && (me.role === 'reviewer' || me.role === 'admin')

  return (
    <div>
      <Link to="/app" className="inline-flex items-center gap-1.5 text-small text-ink-2 hover:text-ink mb-4"><ArrowLeft className="size-4" />Overview</Link>
      <div className="flex flex-wrap items-end justify-between gap-4 mb-5">
        <div>
          <h1 className="text-h1">{s.patient_ref ? `Patient ${s.patient_ref}` : 'Unlinked screening'}</h1>
          <p className="text-ink-2 mt-1">
            Screened {fmtDate(s.created_at)}
            {s.patient_id && <> · <Link className="text-accent-ink underline underline-offset-2" to={`/app/patients/${s.patient_id}`}>screening history</Link></>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" icon={<MessageSquareText className="size-4" />} onClick={() => setCopilot(true)}>Ask Copilot</Button>
          {done && <a href={`/api/screenings/${s.id}/report.pdf`} className="inline-flex items-center gap-2 h-10 px-4 rounded-sm text-small font-semibold bg-accent text-white hover:bg-accent-ink"><Download className="size-4" />Download report</a>}
        </div>
      </div>

      <div className="space-y-6">
        <Summary s={s} />

        <Sheet className="p-5">
          {eyes.length > 1 && (
            <div role="tablist" aria-label="Eye" className="flex gap-1 mb-5 border-b border-rule-2">
              {eyes.map((x, i) => (
                <button key={x.image_id} role="tab" aria-selected={i === active} onClick={() => setActive(i)}
                  className={`h-11 px-4 -mb-px border-b-2 text-small flex items-center gap-2 ${i === active ? 'border-accent font-semibold text-ink' : 'border-transparent text-ink-2 hover:text-ink'}`}>
                  {t.eye[x.eye]} <GradeChip grade={eyeGrade(x)} size="sm" />
                </button>
              ))}
            </div>
          )}
          {eyes.length === 1 && <p className="text-small text-ink-2 mb-4">{t.eye[e.eye]}</p>}
          <EyePanel key={e.image_id} e={e} />
        </Sheet>

        <div className="grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] gap-6 items-start">
          <Sheet>
            <SheetHeader title="Screening workflow" sub="Each step the orchestrator ran for this screening" />
            <AgentTimeline screeningId={s.id} live={!done || s.review_status === 'pending'} />
          </Sheet>
          <Sheet>
            <SheetHeader title="Clinician review" sub={canReview ? 'Confirm or correct the AI result. The original AI output is kept unchanged.' : 'Reviews are recorded by clinicians with reviewer access.'} />
            <ReviewPanel key={`${s.id}:${s.status}`} s={s} canReview={!!canReview && done} />
          </Sheet>
        </div>
        <p className="text-micro text-ink-3">{t.notDiagnosis}</p>
      </div>
      <Copilot open={copilot} onClose={() => setCopilot(false)} screeningId={s.id} />
    </div>
  )
}
