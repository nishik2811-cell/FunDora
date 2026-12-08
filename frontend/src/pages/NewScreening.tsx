import { useMutation } from '@tanstack/react-query'
import { ImagePlus, RefreshCw, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState, type DragEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useModel } from '../api/queries'
import type { Screening } from '../api/types'
import { Button, ErrorNote, Field, inputCls, PageHeader, Sheet } from '../components/ui'
import { useI18n } from '../i18n'

export const MAX_BYTES = 10 * 1024 * 1024
export const ACCEPT = ['image/jpeg', 'image/png']

export function checkFile(f: File): string | null {
  if (!ACCEPT.includes(f.type)) return `${f.name} is not a JPG or PNG image.`
  if (f.size > MAX_BYTES) return `${f.name} is ${(f.size / 1048576).toFixed(1)} MB. The limit is 10 MB.`
  if (f.size === 0) return `${f.name} is empty.`
  return null
}

function EyeSlot({ label, hint, file, onFile }: { label: string; hint: string; file: File | null; onFile: (f: File | null) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    if (!file) { setUrl(null); return }
    const u = URL.createObjectURL(file)
    setUrl(u)
    return () => URL.revokeObjectURL(u)
  }, [file])
  const take = (f?: File) => {
    if (!f) return
    const e = checkFile(f)
    setErr(e)
    if (!e) onFile(f)
  }
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files[0]) }

  return (
    <div>
      <div className="flex items-baseline justify-between mb-2">
        <h2 className="text-h2">{label}</h2>
        <span className="text-micro text-ink-3">{hint}</span>
      </div>
      <input ref={input} type="file" accept={ACCEPT.join(',')} className="sr-only" tabIndex={-1} aria-hidden
        onChange={(e) => { take(e.target.files?.[0]); e.target.value = '' }} />
      {file && url ? (
        <div className="bg-pane rounded-md p-3">
          <img src={url} alt={`${label} preview`} className="w-full aspect-square object-contain rounded-sm" />
          <div className="flex items-center justify-between gap-2 mt-3 text-pane-ink">
            <span className="text-small truncate">{file.name} · {(file.size / 1048576).toFixed(1)} MB</span>
            <span className="flex gap-1 shrink-0">
              <button type="button" onClick={() => input.current?.click()} className="h-8 px-2.5 inline-flex items-center gap-1.5 rounded-sm text-small hover:bg-pane-2"><RefreshCw className="size-3.5" />Replace</button>
              <button type="button" onClick={() => onFile(null)} className="h-8 px-2.5 inline-flex items-center gap-1.5 rounded-sm text-small hover:bg-pane-2"><Trash2 className="size-3.5" />Remove</button>
            </span>
          </div>
        </div>
      ) : (
        <button type="button" onClick={() => input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={drop}
          className={`w-full aspect-square max-h-[420px] rounded-md border-2 border-dashed grid place-items-center text-center px-6 transition-colors ${over ? 'border-accent bg-accent-wash/50' : 'border-rule bg-sheet hover:border-ink-3'}`}>
          <span>
            <span className="mx-auto mb-3 size-16 rounded-full bg-pane grid place-items-center"><ImagePlus className="size-6 text-pane-ink" aria-hidden /></span>
            <span className="block font-semibold">Drop the {label.toLowerCase()} photo here</span>
            <span className="block text-small text-ink-2 mt-1">or click to choose a file · JPG or PNG, up to 10 MB</span>
          </span>
        </button>
      )}
      {err && <p role="alert" className="text-small text-danger mt-2">{err}</p>}
    </div>
  )
}

export default function NewScreening() {
  const { t } = useI18n()
  const nav = useNavigate()
  const { data: model } = useModel()
  const [right, setRight] = useState<File | null>(null)
  const [left, setLeft] = useState<File | null>(null)
  const [ref, setRef] = useState('')
  const [consent, setConsent] = useState(false)
  const submit = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      if (right) fd.append('right', right)
      if (left) fd.append('left', left)
      if (ref.trim()) fd.append('patient_ref', ref.trim())
      fd.append('consent_recorded', String(consent))
      return api<Screening>('/api/screenings', { method: 'POST', body: fd })
    },
    onSuccess: (s) => nav(`/app/screenings/${s.id}`),
  })
  const ready = model?.ready !== false
  return (
    <div>
      <PageHeader title={t.nav.screen} sub="Add a photograph of one or both eyes. Each eye is checked for quality and graded separately." />
      <form onSubmit={(e) => { e.preventDefault(); submit.mutate() }} className="space-y-6">
        <Sheet className="p-5 grid md:grid-cols-2 gap-6">
          <EyeSlot label={t.eye.right} hint="OD" file={right} onFile={setRight} />
          <EyeSlot label={t.eye.left} hint="OS" file={left} onFile={setLeft} />
        </Sheet>
        <Sheet className="p-5 grid md:grid-cols-[1fr_1fr] gap-6 items-start">
          <Field label="Patient reference (optional)" hint="Use your clinic’s anonymised ID, not a name or phone number. Screenings with the same reference are grouped in history.">
            <input className={inputCls} value={ref} maxLength={100} onChange={(e) => setRef(e.target.value)} placeholder="e.g. KNP-0412" />
          </Field>
          <div className="space-y-4">
            <label className="flex gap-3 items-start text-small">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1 size-4 accent-[var(--color-accent)]" required />
              <span>The patient agreed to have these photographs analysed and stored for screening and clinician review.</span>
            </label>
            {!ready && <ErrorNote error={new Error('The screening model is not loaded, so images cannot be analysed right now.')} />}
            {submit.error && <ErrorNote error={submit.error} />}
            <Button type="submit" busy={submit.isPending} disabled={!ready || !consent || (!left && !right)} className="w-full sm:w-auto">
              Screen {left && right ? 'both eyes' : 'image'}
            </Button>
          </div>
        </Sheet>
      </form>
    </div>
  )
}
