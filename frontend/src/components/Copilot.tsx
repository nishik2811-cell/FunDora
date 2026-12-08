// Retina Copilot drawer. Streams Server-Sent Events from POST /api/copilot/messages.
// Every answer shows which records it looked up (tool calls), so clinicians can see where facts came from.
import { useQuery } from '@tanstack/react-query'
import { Database, FileText, Loader2, Send, Sparkles, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'

type Status = { enabled: boolean; reason?: string; model?: string }
type Part =
  | { kind: 'text'; text: string }
  | { kind: 'tool'; name: string; summary?: string; ok?: boolean }
  | { kind: 'draft'; title: string; text: string }
  | { kind: 'error'; text: string }
type Msg = { role: 'user' | 'assistant'; parts: Part[] }

const SUGGESTIONS = [
  'Why was this screening flagged?',
  'What does the heatmap show, and what doesn’t it show?',
  'How reliable is this prediction?',
  'Compare with this patient’s previous screening.',
  'Summarise this screening for the referring clinician.',
  'Which cases are waiting for review?',
]

async function* sse(res: Response) {
  const reader = res.body!.getReader()
  const dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    let i
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const data = chunk.split('\n').filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trimStart()).join('\n')
      if (data) yield JSON.parse(data)
    }
  }
}

function csrf() {
  const c = document.cookie.split('; ').find((x) => x.startsWith('dr_csrf='))
  return c ? decodeURIComponent(c.split('=')[1]) : ''
}

export function Copilot({ open, onClose, screeningId }: { open: boolean; onClose: () => void; screeningId?: string }) {
  const status = useQuery({ queryKey: ['copilot-status'], queryFn: () => api<Status>('/api/copilot/status'), enabled: open, retry: false })
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [conversation, setConversation] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [msgs])
  useEffect(() => { if (open) setTimeout(() => inputRef.current?.focus(), 50) }, [open])
  useEffect(() => {
    if (!open) return
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open, onClose])

  const update = (fn: (parts: Part[]) => Part[]) =>
    setMsgs((m) => [...m.slice(0, -1), { role: 'assistant', parts: fn(m[m.length - 1].parts) }])

  async function send(text: string) {
    if (!text.trim() || busy) return
    setInput('')
    setBusy(true)
    setMsgs((m) => [...m, { role: 'user', parts: [{ kind: 'text', text }] }, { role: 'assistant', parts: [] }])
    try {
      const res = await fetch('/api/copilot/messages', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf(), Accept: 'text/event-stream' },
        body: JSON.stringify({ conversation_id: conversation, screening_id: screeningId ?? null, message: text }),
      })
      if (!res.ok) {
        const b = await res.json().catch(() => null)
        throw new Error(b?.error?.message ?? `Copilot request failed (${res.status})`)
      }
      for await (const ev of sse(res)) {
        if (ev.type === 'conversation') setConversation(ev.conversation_id)
        else if (ev.type === 'text') update((p) => (p.at(-1)?.kind === 'text' ? [...p.slice(0, -1), { kind: 'text', text: (p.at(-1) as { text: string }).text + ev.text }] : [...p, { kind: 'text', text: ev.text }]))
        else if (ev.type === 'tool_call') update((p) => [...p, { kind: 'tool', name: ev.label ?? ev.name }])
        else if (ev.type === 'tool_result') update((p) => p.map((x, i) => (i === p.length - 1 || (x.kind === 'tool' && x.ok === undefined)) && x.kind === 'tool' && x.ok === undefined ? { ...x, ok: ev.ok, summary: ev.summary } : x))
        else if (ev.type === 'draft') update((p) => [...p, { kind: 'draft', title: ev.title, text: ev.text }])
        else if (ev.type === 'error') update((p) => [...p, { kind: 'error', text: ev.message }])
      }
    } catch (e) {
      update((p) => [...p, { kind: 'error', text: e instanceof Error ? e.message : 'Copilot failed' }])
    } finally {
      setBusy(false)
    }
  }

  if (!open) return null
  const enabled = status.data?.enabled
  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Retina Copilot">
      <div className="absolute inset-0 bg-ink/30" onClick={onClose} />
      <aside className="absolute right-0 top-0 bottom-0 w-full sm:w-[460px] bg-paper border-l border-rule flex flex-col">
        <header className="flex items-start justify-between gap-3 px-5 py-4 border-b border-rule bg-sheet">
          <div>
            <h2 className="text-h2 flex items-center gap-2"><Sparkles className="size-4 text-accent" />Retina Copilot</h2>
            <p className="text-micro text-ink-2 mt-0.5">Answers from this clinic’s records and the model’s outputs. It cannot change records or make diagnoses.</p>
          </div>
          <button onClick={onClose} className="size-9 grid place-items-center rounded-sm hover:bg-rule-2" aria-label="Close Copilot"><X className="size-4" /></button>
        </header>

        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5" aria-live="polite">
          {status.isLoading && <p className="text-small text-ink-2">Connecting…</p>}
          {status.isError && <p className="text-small text-ink-2">Copilot is not available on this server.</p>}
          {status.data && !enabled && (
            <div className="rounded-md border border-rule bg-sheet px-4 py-3 text-small">
              <p className="font-semibold">Copilot is turned off</p>
              <p className="text-ink-2 mt-1">{status.data.reason ?? 'No language model is configured.'} Screening, grading and reports work without it.</p>
            </div>
          )}
          {enabled && msgs.length === 0 && (
            <div>
              <p className="text-small text-ink-2 mb-3">Try asking</p>
              <div className="flex flex-col gap-2">
                {SUGGESTIONS.map((s) => (
                  <button key={s} onClick={() => send(s)} className="text-left text-small px-3 py-2 rounded-sm border border-rule bg-sheet hover:border-accent">{s}</button>
                ))}
              </div>
            </div>
          )}
          {msgs.map((m, i) => m.role === 'user' ? (
            <div key={i} className="ml-10 rounded-md bg-ink text-white px-4 py-2.5 text-small whitespace-pre-wrap">{(m.parts[0] as { text: string }).text}</div>
          ) : (
            <div key={i} className="space-y-2.5">
              {m.parts.length === 0 && busy && <p className="text-small text-ink-2 flex items-center gap-2"><Loader2 className="size-4 animate-spin" />Thinking</p>}
              {m.parts.map((p, j) => p.kind === 'text' ? (
                <div key={j} className="text-small leading-relaxed whitespace-pre-wrap">{p.text}</div>
              ) : p.kind === 'tool' ? (
                <div key={j} className="flex items-start gap-2 text-micro text-ink-2 border-l-2 border-rule pl-2.5">
                  <Database className="size-3.5 mt-px shrink-0" aria-hidden />
                  <span>Looked up <span className="font-semibold">{p.name}</span>{p.summary ? `: ${p.summary}` : p.ok === undefined ? '…' : ''}{p.ok === false && ' (failed)'}</span>
                </div>
              ) : p.kind === 'draft' ? (
                <div key={j} className="rounded-md border border-accent/40 bg-accent-wash/40 p-3">
                  <p className="text-micro font-semibold text-accent-ink flex items-center gap-1.5"><FileText className="size-3.5" />Draft for your review · {p.title}</p>
                  <p className="text-small mt-1.5 whitespace-pre-wrap">{p.text}</p>
                  <div className="flex gap-2 mt-2">
                    <button onClick={() => navigator.clipboard.writeText(p.text)} className="text-micro font-semibold text-accent-ink underline underline-offset-2">Copy</button>
                    <span className="text-micro text-ink-3">Not saved. Paste it into the review form if you want to use it.</span>
                  </div>
                </div>
              ) : (
                <p key={j} role="alert" className="text-small text-danger">{p.text}</p>
              ))}
            </div>
          ))}
          <div ref={end} />
        </div>

        <form className="border-t border-rule bg-sheet p-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); send(input) }}>
          <textarea ref={inputRef} rows={2} value={input} disabled={!enabled || busy} onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input) } }}
            placeholder={enabled ? 'Ask about this screening, the model, or the review queue' : 'Copilot is off'}
            className="flex-1 resize-none rounded-sm border border-rule bg-paper px-3 py-2 text-small focus:outline-none focus:border-accent" aria-label="Message" />
          <button type="submit" disabled={!enabled || busy || !input.trim()} className="size-10 self-end grid place-items-center rounded-sm bg-accent text-white disabled:bg-ink-3" aria-label="Send">
            {busy ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
          </button>
        </form>
      </aside>
    </div>
  )
}
