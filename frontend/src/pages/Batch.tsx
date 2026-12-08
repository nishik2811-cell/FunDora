import { useMutation, useQueries } from '@tanstack/react-query'
import { Download, FolderUp, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { useBatch, useModel } from '../api/queries'
import type { Batch as BatchT, Eye, Screening } from '../api/types'
import { Button, ErrorNote, GradeChip, inputCls, PageHeader, Sheet, SheetHeader, Spinner, StatusTag } from '../components/ui'
import { useI18n } from '../i18n'
import { checkFile } from './NewScreening'
import { eyeGrade } from './Results'

type Row = { file: File; eye: Eye; ref: string; error: string | null }

/** Guess eye from common filename conventions; the user confirms in the table (never trusted silently). */
const guessEye = (name: string): Eye => (/(^|[^a-z])(od|right)([^a-z]|$)/i.test(name) ? 'right' : /(^|[^a-z])(os|left)([^a-z]|$)/i.test(name) ? 'left' : 'unknown')

function Upload() {
  const { t } = useI18n()
  const nav = useNavigate()
  const { data: model } = useModel()
  const input = useRef<HTMLInputElement>(null)
  const [rows, setRows] = useState<Row[]>([])
  const [consent, setConsent] = useState(false)
  const add = (files: FileList | null) => {
    if (!files) return
    setRows((r) => [...r, ...[...files].map((f) => ({ file: f, eye: guessEye(f.name), ref: '', error: checkFile(f) }))].slice(0, 50))
  }
  const valid = rows.filter((r) => !r.error)
  const submit = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      valid.forEach((r) => fd.append('files[]', r.file))
      fd.append('manifest', JSON.stringify(valid.map((r, i) => ({ index: i, eye: r.eye, patient_ref: r.ref.trim() || null }))))
      fd.append('consent_recorded', String(consent))
      return api<BatchT>('/api/screenings/batch', { method: 'POST', body: fd })
    },
    onSuccess: (b) => nav(`/app/batch/${b.id}`),
  })
  return (
    <div>
      <PageHeader title="Batch screening" sub="Upload up to 50 images at once, for example from a screening camp. Each image becomes its own screening; one failed image does not stop the rest." />
      <Sheet>
        <div className="flex flex-wrap items-center gap-3 px-5 py-4 border-b border-rule-2"
          onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); add(e.dataTransfer.files) }}>
          <input ref={input} type="file" multiple accept="image/jpeg,image/png" className="sr-only" onChange={(e) => { add(e.target.files); e.target.value = '' }} />
          <Button variant="secondary" icon={<FolderUp className="size-4" />} onClick={() => input.current?.click()} disabled={rows.length >= 50}>Add images</Button>
          <span className="text-small text-ink-2">or drop files here · {rows.length}/50 · eye is guessed from names like “_OD” / “_left”; check it below</span>
        </div>
        {rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-small">
              <thead><tr className="text-left text-ink-2 border-b border-rule-2">
                <th className="font-normal px-5 py-2">File</th><th className="font-normal px-3 py-2">Eye</th><th className="font-normal px-3 py-2">Patient reference</th><th className="px-5 py-2"><span className="sr-only">Remove</span></th>
              </tr></thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i} className="border-b border-rule-2 last:border-0">
                    <td className="px-5 py-2"><span className="block max-w-[260px] truncate">{r.file.name}</span>{r.error && <span className="text-micro text-danger">{r.error}</span>}</td>
                    <td className="px-3 py-2">
                      <select aria-label={`Eye for ${r.file.name}`} value={r.eye} disabled={!!r.error} className={`${inputCls} h-9 w-36`} onChange={(e) => setRows((x) => x.map((y, j) => j === i ? { ...y, eye: e.target.value as Eye } : y))}>
                        {(['right', 'left', 'unknown'] as const).map((e) => <option key={e} value={e}>{t.eye[e]}</option>)}
                      </select>
                    </td>
                    <td className="px-3 py-2"><input aria-label={`Patient reference for ${r.file.name}`} value={r.ref} disabled={!!r.error} maxLength={100} className={`${inputCls} h-9 w-44`} onChange={(e) => setRows((x) => x.map((y, j) => j === i ? { ...y, ref: e.target.value } : y))} /></td>
                    <td className="px-5 py-2 text-right"><button onClick={() => setRows((x) => x.filter((_, j) => j !== i))} className="size-8 grid place-items-center rounded-sm hover:bg-rule-2 ml-auto" aria-label={`Remove ${r.file.name}`}><X className="size-4" /></button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="px-5 py-4 border-t border-rule-2 space-y-3">
          <label className="flex gap-3 items-start text-small">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1 size-4 accent-[var(--color-accent)]" />
            <span>Every patient in this batch agreed to have their photographs analysed and stored.</span>
          </label>
          {model && !model.ready && <ErrorNote error={new Error('The screening model is not loaded, so images cannot be analysed right now.')} />}
          {submit.error && <ErrorNote error={submit.error} />}
          <Button onClick={() => submit.mutate()} busy={submit.isPending} disabled={!valid.length || !consent || model?.ready === false}>
            Screen {valid.length} image{valid.length === 1 ? '' : 's'}
          </Button>
        </div>
      </Sheet>
    </div>
  )
}

function Progress({ id }: { id: string }) {
  const { t } = useI18n()
  const { data: b, error, refetch } = useBatch(id)
  const [filter, setFilter] = useState('')
  const screenings = useQueries({
    queries: (b?.items ?? []).map((it) => ({ queryKey: ['screening', it.screening_id, it.status], queryFn: () => api<Screening>(`/api/screenings/${it.screening_id}`), enabled: it.status !== 'queued' && it.status !== 'processing' })),
  })
  if (error) return <ErrorNote error={error} retry={() => refetch()} />
  if (!b) return <Spinner label="Loading batch" />
  const done = b.completed + b.failed
  const rows = b.items.map((it, i) => ({ it, s: screenings[i]?.data }))
  const shown = rows.filter(({ s }) => !filter || (s && s.eyes[0] && eyeGrade(s.eyes[0]) === filter))
  return (
    <div>
      <PageHeader title="Batch results" sub={`${b.total} images · ${b.completed} analysed · ${b.failed} failed`}
        actions={<a href={`/api/batches/${b.id}/results.csv`} className="inline-flex items-center gap-2 h-10 px-4 rounded-sm text-small font-semibold border border-rule bg-sheet hover:border-ink-3"><Download className="size-4" />Export CSV</a>} />
      <div className="h-2 rounded-sm bg-rule-2 overflow-hidden mb-6" role="progressbar" aria-valuemin={0} aria-valuemax={b.total} aria-valuenow={done} aria-label="Batch progress">
        <div className="h-full bg-accent transition-[width] duration-500" style={{ width: `${(done / b.total) * 100}%` }} />
      </div>
      <Sheet>
        <SheetHeader title="Images" aside={
          <select aria-label="Filter by grade" value={filter} onChange={(e) => setFilter(e.target.value)} className={`${inputCls} h-9 w-44`}>
            <option value="">All results</option>
            {(['no_dr', 'mild', 'moderate', 'severe_pdr'] as const).map((g) => <option key={g} value={g}>{t.gradeShort[g]}</option>)}
            <option value="ungradable">Ungradable</option>
          </select>} />
        <table className="w-full text-small">
          <tbody>
            {shown.map(({ it, s }) => (
              <tr key={it.index} className="border-b border-rule-2 last:border-0">
                <td className="px-5 py-2.5 text-ink-3 w-12 tabular-nums">{it.index + 1}</td>
                <td className="px-3 py-2.5">{s?.patient_ref ?? '—'}</td>
                <td className="px-3 py-2.5 text-ink-2">{s ? t.eye[s.eyes[0]?.eye ?? 'unknown'] : ''}</td>
                <td className="px-3 py-2.5">
                  {it.status === 'failed' ? <StatusTag tone="danger">{it.error?.message ?? 'Failed'}</StatusTag>
                    : s?.eyes[0] ? <GradeChip grade={eyeGrade(s.eyes[0])} size="sm" /> : <StatusTag tone="accent">Analysing</StatusTag>}
                </td>
                <td className="px-5 py-2.5 text-right"><Link to={`/app/screenings/${it.screening_id}`} className="text-accent-ink hover:underline">Open</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Sheet>
    </div>
  )
}

export default function Batch() {
  const { id } = useParams()
  return id ? <Progress id={id} /> : <Upload />
}
