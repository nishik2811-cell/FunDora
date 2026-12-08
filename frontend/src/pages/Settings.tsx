import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { useMe, useModel } from '../api/queries'
import { PageHeader, Sheet, SheetHeader, StatusTag } from '../components/ui'
import { useI18n } from '../i18n'

export default function Settings() {
  const { t, lang, setLang } = useI18n()
  const { data: me } = useMe()
  const { data: model } = useModel()
  const copilot = useQuery({ queryKey: ['copilot-status'], queryFn: () => api<{ enabled: boolean; reason?: string; model?: string }>('/api/copilot/status'), retry: false })
  return (
    <div className="max-w-[860px]">
      <PageHeader title={t.nav.settings} />
      <div className="space-y-6">
        <Sheet>
          <SheetHeader title="Account" />
          <dl className="px-5 py-4 grid grid-cols-[140px_1fr] gap-y-2 text-small">
            <dt className="text-ink-2">Name</dt><dd>{me?.name}</dd>
            <dt className="text-ink-2">Role</dt><dd className="capitalize">{me?.role}</dd>
            <dt className="text-ink-2">Permissions</dt>
            <dd>{me?.role === 'screener' ? 'Upload and view screenings. Reviews need a reviewer account.' : me?.role === 'reviewer' ? 'Upload, view and review screenings.' : 'Full access, including reviews.'}</dd>
          </dl>
          <p className="px-5 pb-4 text-micro text-ink-3">Accounts and passwords are managed by your clinic administrator.</p>
        </Sheet>
        <Sheet>
          <SheetHeader title="Language" sub="Applies to menus and result explanations." />
          <div className="px-5 py-4 flex gap-2" role="radiogroup" aria-label="Language">
            {(['en', 'hi'] as const).map((l) => (
              <button key={l} role="radio" aria-checked={lang === l} onClick={() => setLang(l)}
                className={`h-10 px-4 rounded-sm border text-small ${lang === l ? 'border-ink bg-ink text-white' : 'border-rule hover:border-ink-3'}`}>
                {l === 'en' ? 'English' : 'हिंदी (Hindi)'}
              </button>
            ))}
          </div>
          {lang === 'hi' && <p className="px-5 pb-4 text-micro text-ink-3">{t.clinicalNote}</p>}
        </Sheet>
        <Sheet>
          <SheetHeader title="System status" />
          <dl className="px-5 py-4 grid grid-cols-[140px_1fr] gap-y-3 text-small items-center">
            <dt className="text-ink-2">Screening model</dt>
            <dd>{model?.ready ? <StatusTag tone="ok">Loaded · {model.version}</StatusTag> : <StatusTag tone="warn">Not loaded</StatusTag>}</dd>
            <dt className="text-ink-2">Retina Copilot</dt>
            <dd>{copilot.data?.enabled ? <StatusTag tone="ok">On · {copilot.data.model}</StatusTag> : <StatusTag>{copilot.data?.reason ?? 'Off'}</StatusTag>}</dd>
          </dl>
        </Sheet>
      </div>
    </div>
  )
}
