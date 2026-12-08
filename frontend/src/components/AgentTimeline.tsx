// Orchestrator run for one screening, as a vertical sequence (it IS a sequence, so numbered steps are honest).
import { Check, CircleDashed, Hand, Loader2, RotateCcw, X } from 'lucide-react'
import { useAgentRun, type AgentStep } from '../api/queries'
import { ErrorNote, Spinner } from './ui'

const LABELS: Record<string, [string, string]> = {
  ingest: ['Image received', 'Validated, sanitised and stored'],
  quality: ['Image quality check', 'Can this photo be graded reliably?'],
  classify: ['DR grading model', 'Trained CNN predicts severity'],
  explain: ['Explanation', 'Grad-CAM attention map'],
  triage: ['Triage rules', 'Predefined screening rules decide the next step'],
  clinician_review: ['Clinician review', 'Paused until a clinician signs off'],
  report: ['Report', 'PDF built from recorded results'],
  followup: ['Follow-up tracking', 'Pending actions recorded'],
}

function label(node: string): [string, string] {
  if (node.startsWith('copilot:')) return ['Copilot lookup', node.slice(8).replace(/_/g, ' ')]
  return LABELS[node] ?? [node.replace(/_/g, ' '), '']
}

function summary(s: AgentStep): string | null {
  const o = s.output_summary
  if (!o) return null
  if (typeof o === 'string') return o
  return Object.entries(o).filter(([, v]) => v !== null && typeof v !== 'object').slice(0, 4).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v}`).join(' · ')
}

const icon = {
  started: <Loader2 className="size-3.5 animate-spin" />,
  succeeded: <Check className="size-3.5" />,
  failed: <X className="size-3.5" />,
  retried: <RotateCcw className="size-3.5" />,
  interrupted: <Hand className="size-3.5" />,
}
const tone = {
  started: 'bg-accent-wash text-accent-ink', succeeded: 'bg-g0-wash text-g0', failed: 'bg-danger-wash text-danger',
  retried: 'bg-g2-wash text-g2', interrupted: 'bg-accent text-white',
}

export function AgentTimeline({ screeningId, live }: { screeningId: string; live: boolean }) {
  const { data, isLoading, error, refetch } = useAgentRun(screeningId, live)
  if (isLoading) return <Spinner label="Loading workflow" />
  if (error) return <div className="p-5"><ErrorNote error={error} retry={() => refetch()} /></div>
  if (!data || data.steps.length === 0) {
    return <p className="px-5 py-6 text-small text-ink-2 flex items-center gap-2"><CircleDashed className="size-4" />No orchestrator run is recorded for this screening.</p>
  }
  return (
    <ol className="px-5 py-4">
      {data.steps.map((s, i) => {
        const [title, sub] = label(s.node)
        const detail = summary(s)
        return (
          <li key={s.id} className="relative flex gap-3 pb-4 last:pb-0">
            {i < data.steps.length - 1 && <span className="absolute left-[11px] top-6 bottom-0 w-px bg-rule" aria-hidden />}
            <span className={`relative z-10 size-6 shrink-0 rounded-full grid place-items-center ${tone[s.status]}`} aria-label={s.status}>{icon[s.status]}</span>
            <div className="min-w-0 flex-1 pt-0.5">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <p className="text-small font-semibold">{title}</p>
                <p className="text-micro text-ink-3">
                  {new Date(s.started_at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
                  {s.duration_ms != null && ` · ${s.duration_ms < 1000 ? `${s.duration_ms} ms` : `${(s.duration_ms / 1000).toFixed(1)} s`}`}
                </p>
              </div>
              {sub && <p className="text-micro text-ink-2">{sub}</p>}
              {detail && <p className="text-micro text-ink-2 mt-1 break-words">{detail}</p>}
              {s.error_code && <p className="text-micro text-danger mt-1">Error: {s.error_code.replace(/_/g, ' ')}</p>}
              {(s.model_version || s.rule_version) && (
                <p className="text-micro text-ink-3 mt-0.5 font-mono">{s.model_version ?? ''}{s.model_version && s.rule_version ? ' · ' : ''}{s.rule_version ? `rules ${s.rule_version}` : ''}</p>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
