import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useLogin, useMe } from '../api/queries'
import { Logo } from '../components/AppShell'
import { Button, ErrorNote, Field, inputCls } from '../components/ui'
import { useI18n } from '../i18n'

export default function Login() {
  const { t } = useI18n()
  const { data: me } = useMe()
  const login = useLogin()
  const nav = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/app'
  const [u, setU] = useState('')
  const [p, setP] = useState('')
  if (me) return <Navigate to={from} replace />
  return (
    <div className="min-h-screen grid lg:grid-cols-2">
      <div className="hidden lg:flex bg-pane text-pane-ink p-12 flex-col justify-between">
        <Logo dark />
        <p className="text-h2 text-white max-w-[28ch] font-normal leading-snug">
          Every result is a screening aid. Clinicians review flagged and uncertain cases before anything is final.
        </p>
      </div>
      <div className="flex items-center justify-center p-6">
        <form className="w-full max-w-sm space-y-5" onSubmit={(e) => { e.preventDefault(); login.mutate({ username: u, password: p }, { onSuccess: () => nav(from, { replace: true }) }) }}>
          <div className="lg:hidden mb-8"><Logo /></div>
          <div>
            <h1 className="text-h1">{t.signIn}</h1>
            <p className="text-small text-ink-2 mt-1">Use the account your clinic administrator created for you.</p>
          </div>
          <Field label={t.username}><input className={inputCls} autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} required /></Field>
          <Field label={t.password}><input className={inputCls} type="password" autoComplete="current-password" value={p} onChange={(e) => setP(e.target.value)} required /></Field>
          {login.error && <ErrorNote error={login.error} />}
          <Button type="submit" busy={login.isPending} className="w-full">{t.signIn}</Button>
        </form>
      </div>
    </div>
  )
}
