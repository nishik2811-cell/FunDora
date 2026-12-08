import { BarChart3, ClipboardCheck, Cpu, Layers3, LayoutGrid, LogOut, Menu, ScanEye, Settings, Users, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useLogout, useMe, useModel, useScreenings } from '../api/queries'
import { useI18n } from '../i18n'

export function Logo({ dark = false }: { dark?: boolean }) {
  const { t } = useI18n()
  return (
    <span className={`inline-flex items-center gap-2.5 font-bold text-h2 ${dark ? 'text-white' : 'text-ink'}`}>
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <circle cx="16" cy="16" r="15" fill="#0c1417" />
        <circle cx="16" cy="16" r="11" fill="#c2552b" />
        <circle cx="20.5" cy="15" r="2.6" fill="#f2c27a" />
        <path d="M20 13c-4-3-9-3-12 0M20 17c-4 3-9 3-12 0" stroke="#7a1f12" strokeWidth="1.2" fill="none" />
      </svg>
      {t.appName}
    </span>
  )
}

function NavItem({ to, icon: Icon, children, badge, onClick }: { to: string; icon: typeof ScanEye; children: ReactNode; badge?: number; onClick?: () => void }) {
  return (
    <NavLink to={to} end={to === '/app'} onClick={onClick}
      className={({ isActive }) => `flex items-center gap-3 h-10 px-3 rounded-sm text-small transition-colors ${isActive ? 'bg-sheet text-ink font-semibold shadow-[inset_3px_0_0_var(--color-accent)]' : 'text-ink-2 hover:text-ink hover:bg-sheet/60'}`}>
      <Icon className="size-[18px]" aria-hidden />
      <span className="flex-1">{children}</span>
      {!!badge && <span className="min-w-5 h-5 px-1.5 grid place-items-center rounded-sm bg-g2-wash text-g2 text-micro font-semibold">{badge}</span>}
    </NavLink>
  )
}

export function AppShell() {
  const { t, lang, setLang } = useI18n()
  const { data: me } = useMe()
  const { data: model } = useModel()
  const pending = useScreenings({ review_status: 'pending', page_size: 1 })
  const logout = useLogout()
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const close = () => setOpen(false)

  const sidebar = (
    <nav aria-label="Main" className="flex flex-col h-full p-4 gap-1">
      <div className="px-2 pb-5 pt-1"><Logo /></div>
      <NavItem to="/app" icon={LayoutGrid} onClick={close}>{t.nav.dashboard}</NavItem>
      <NavItem to="/app/screen" icon={ScanEye} onClick={close}>{t.nav.screen}</NavItem>
      <NavItem to="/app/batch" icon={Layers3} onClick={close}>{t.nav.batch}</NavItem>
      <NavItem to="/app/review" icon={ClipboardCheck} badge={pending.data?.total} onClick={close}>{t.nav.review}</NavItem>
      <NavItem to="/app/patients" icon={Users} onClick={close}>{t.nav.history}</NavItem>
      <NavItem to="/app/analytics" icon={BarChart3} onClick={close}>{t.nav.analytics}</NavItem>
      <div className="mt-auto pt-4 flex flex-col gap-1">
        <NavItem to="/app/model" icon={Cpu} onClick={close}>{t.nav.model}</NavItem>
        <NavItem to="/app/settings" icon={Settings} onClick={close}>{t.nav.settings}</NavItem>
        <div className="mt-3 rounded-md border border-rule bg-sheet/70 px-3 py-2.5 text-micro text-ink-2">
          <div className="flex items-center gap-2">
            <span className={`size-2 rounded-full ${model?.ready ? 'bg-g0' : 'bg-g2'}`} aria-hidden />
            {model?.ready ? <>Model <span className="font-mono">{model.version}</span></> : 'Model not loaded'}
          </div>
        </div>
        {me && (
          <div className="flex items-center justify-between gap-2 px-2 pt-3">
            <div className="min-w-0">
              <div className="text-small font-semibold truncate">{me.name}</div>
              <div className="text-micro text-ink-2 capitalize">{me.role}</div>
            </div>
            <button onClick={() => logout.mutate(undefined, { onSettled: () => nav('/login') })}
              className="size-9 grid place-items-center rounded-sm text-ink-2 hover:bg-sheet hover:text-ink" aria-label={t.signOut} title={t.signOut}>
              <LogOut className="size-4" />
            </button>
          </div>
        )}
        <div className="flex gap-1 px-2 pt-2" role="group" aria-label="Language">
          {(['en', 'hi'] as const).map((l) => (
            <button key={l} onClick={() => setLang(l)} aria-pressed={lang === l}
              className={`h-7 px-2 rounded-sm text-micro ${lang === l ? 'bg-ink text-white' : 'text-ink-2 hover:bg-sheet'}`}>
              {l === 'en' ? 'English' : 'हिंदी'}
            </button>
          ))}
        </div>
      </div>
    </nav>
  )

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[248px_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 bg-sheet px-3 py-2 rounded-sm">Skip to content</a>
      <aside className="hidden lg:block sticky top-0 h-screen border-r border-rule">{sidebar}</aside>
      <header className="lg:hidden sticky top-0 z-30 flex items-center justify-between px-4 h-14 bg-paper/95 backdrop-blur border-b border-rule">
        <Logo />
        <button onClick={() => setOpen(true)} className="size-10 grid place-items-center rounded-sm" aria-label="Open menu" aria-expanded={open}><Menu /></button>
      </header>
      {open && (
        <div className="lg:hidden fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-ink/40" onClick={close} />
          <div className="absolute left-0 top-0 bottom-0 w-[280px] bg-paper overflow-y-auto">
            <button onClick={close} className="absolute right-3 top-3 size-9 grid place-items-center" aria-label="Close menu"><X /></button>
            {sidebar}
          </div>
        </div>
      )}
      <main id="main" className="min-w-0 px-4 sm:px-6 lg:px-10 py-6 lg:py-9 max-w-[1400px]">
        <Outlet />
      </main>
    </div>
  )
}
