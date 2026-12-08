// Base components. One radius per role: controls 3px, sheets 6px; the fundus pane is round by nature.
import { AlertTriangle, Loader2 } from 'lucide-react'
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { Grade } from '../api/types'
import { useI18n } from '../i18n'

type Variant = 'primary' | 'secondary' | 'quiet' | 'danger'
const variants: Record<Variant, string> = {
  primary: 'bg-accent text-white hover:bg-accent-ink disabled:bg-ink-3',
  secondary: 'bg-sheet text-ink border border-rule hover:border-ink-3 disabled:text-ink-3',
  quiet: 'text-accent-ink hover:bg-accent-wash disabled:text-ink-3',
  danger: 'bg-danger text-white hover:brightness-110',
}

export function Button({ variant = 'primary', busy, icon, children, className = '', ...p }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean; icon?: ReactNode }) {
  return (
    <button {...p} disabled={p.disabled || busy}
      className={`inline-flex items-center justify-center gap-2 h-10 px-4 rounded-sm text-small font-semibold transition-colors disabled:cursor-not-allowed ${variants[variant]} ${className}`}>
      {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  )
}

export function ButtonLink({ to, variant = 'primary', icon, children, className = '' }:
  { to: string; variant?: Variant; icon?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <Link to={to} className={`inline-flex items-center justify-center gap-2 h-10 px-4 rounded-sm text-small font-semibold transition-colors ${variants[variant]} ${className}`}>
      {icon}{children}
    </Link>
  )
}

export const gradeColor: Record<Grade | 'ungradable' | 'pending', { fg: string; bg: string; bar: string }> = {
  no_dr: { fg: 'text-g0', bg: 'bg-g0-wash', bar: 'bg-g0' },
  mild: { fg: 'text-g1', bg: 'bg-g1-wash', bar: 'bg-g1' },
  moderate: { fg: 'text-g2', bg: 'bg-g2-wash', bar: 'bg-g2' },
  severe_pdr: { fg: 'text-g3', bg: 'bg-g3-wash', bar: 'bg-g3' },
  ungradable: { fg: 'text-gx', bg: 'bg-gx-wash', bar: 'bg-gx' },
  pending: { fg: 'text-ink-2', bg: 'bg-rule-2', bar: 'bg-rule' },
}

/** Severity chip: a filled square encodes rank (0–3 filled ticks) so grade never depends on colour alone. */
export function GradeChip({ grade, size = 'md' }: { grade: Grade | 'ungradable' | 'pending'; size?: 'sm' | 'md' }) {
  const { t } = useI18n()
  const c = gradeColor[grade]
  const rank = { no_dr: 0, mild: 1, moderate: 2, severe_pdr: 3 }[grade as Grade]
  const label = grade === 'ungradable' ? t.ungradableShort : grade === 'pending' ? 'Processing' : t.gradeShort[grade]
  return (
    <span className={`inline-flex items-center gap-2 rounded-sm ${c.bg} ${c.fg} ${size === 'sm' ? 'px-1.5 py-0.5 text-micro' : 'px-2 py-1 text-small'} font-semibold whitespace-nowrap`}>
      {rank !== undefined && (
        <span className="flex gap-px" aria-hidden>
          {[0, 1, 2].map((i) => <span key={i} className={`w-1 h-2.5 rounded-[1px] ${i < rank ? 'bg-current' : 'bg-current opacity-20'}`} />)}
        </span>
      )}
      {label}
    </span>
  )
}

export function StatusTag({ tone = 'neutral', children }: { tone?: 'neutral' | 'warn' | 'ok' | 'danger' | 'accent'; children: ReactNode }) {
  const tones = {
    neutral: 'bg-rule-2 text-ink-2', warn: 'bg-g2-wash text-g2', ok: 'bg-g0-wash text-g0',
    danger: 'bg-danger-wash text-danger', accent: 'bg-accent-wash text-accent-ink',
  }
  return <span className={`inline-flex items-center gap-1.5 rounded-sm px-2 py-0.5 text-micro font-semibold whitespace-nowrap ${tones[tone]}`}>{children}</span>
}

export function Sheet({ children, className = '', as: As = 'section' }: { children: ReactNode; className?: string; as?: 'section' | 'div' | 'article' }) {
  return <As className={`bg-sheet border border-rule rounded-md ${className}`}>{children}</As>
}

export function SheetHeader({ title, aside, sub }: { title: ReactNode; aside?: ReactNode; sub?: ReactNode }) {
  return (
    <header className="flex items-start justify-between gap-4 px-5 pt-4 pb-3 border-b border-rule-2">
      <div>
        <h2 className="text-h2">{title}</h2>
        {sub && <p className="text-small text-ink-2 mt-0.5">{sub}</p>}
      </div>
      {aside}
    </header>
  )
}

export function Spinner({ label }: { label: string }) {
  return (
    <div role="status" className="flex items-center gap-3 text-ink-2 text-small py-10 justify-center">
      <Loader2 className="size-5 animate-spin text-accent" aria-hidden />{label}
    </div>
  )
}

export function ErrorNote({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof Error ? error.message : 'Something went wrong.'
  return (
    <div role="alert" className="flex items-start gap-3 rounded-md border border-danger/30 bg-danger-wash px-4 py-3 text-small text-danger">
      <AlertTriangle className="size-4 mt-0.5 shrink-0" aria-hidden />
      <div className="flex-1">{msg}</div>
      {retry && <button onClick={retry} className="font-semibold underline underline-offset-2">Try again</button>}
    </div>
  )
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="px-6 py-12 text-center max-w-md mx-auto">
      <p className="text-h2">{title}</p>
      {children && <p className="text-small text-ink-2 mt-2">{children}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function Field({ label, hint, error, children }: { label: string; hint?: string; error?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="block text-small font-semibold mb-1.5">{label}</span>
      {children}
      {hint && !error && <span className="block text-micro text-ink-2 mt-1">{hint}</span>}
      {error && <span className="block text-micro text-danger mt-1">{error}</span>}
    </label>
  )
}

export const inputCls = 'w-full h-10 px-3 rounded-sm border border-rule bg-sheet text-body placeholder:text-ink-3 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20'

export function PageHeader({ title, sub, actions }: { title: string; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 mb-6">
      <div>
        <h1 className="text-h1">{title}</h1>
        {sub && <p className="text-ink-2 mt-1 max-w-[65ch]">{sub}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  )
}

export const pct = (p: number | null | undefined, digits = 0) => (p == null ? '—' : `${(p * 100).toFixed(digits)}%`)
export const fmtDate = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
