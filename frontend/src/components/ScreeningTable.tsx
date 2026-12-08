import { Link, useNavigate } from 'react-router-dom'
import type { Screening } from '../api/types'
import { eyeGrade, humanize } from '../pages/Results'
import { useI18n } from '../i18n'
import { fmtDate, GradeChip, StatusTag } from './ui'

export function ReviewTag({ s }: { s: Screening }) {
  if (s.status === 'queued' || s.status === 'processing') return <StatusTag tone="accent">Analysing</StatusTag>
  if (s.status === 'failed') return <StatusTag tone="danger">Failed</StatusTag>
  return s.review_status === 'pending' ? <StatusTag tone="warn">Awaiting review</StatusTag>
    : s.review_status === 'reviewed' ? <StatusTag tone="ok">Reviewed</StatusTag> : <StatusTag>No review needed</StatusTag>
}

/** Screenings as a dense table; rows open the result. Collapses to stacked rows on small screens. */
export function ScreeningTable({ items, showPatient = true }: { items: Screening[]; showPatient?: boolean }) {
  const { t } = useI18n()
  const nav = useNavigate()
  const eyeCell = (s: Screening, eye: 'right' | 'left') => {
    const e = s.eyes.find((x) => x.eye === eye)
    return e ? <GradeChip grade={eyeGrade(e)} size="sm" /> : <span className="text-ink-3">—</span>
  }
  const unknown = (s: Screening) => s.eyes.filter((e) => e.eye === 'unknown')
  return (
    <div className="overflow-x-auto">
    <table className="w-full text-small">
      <thead className="hidden md:table-header-group">
        <tr className="text-left text-ink-2 border-b border-rule-2">
          <th scope="col" className="font-normal px-5 py-2.5">Date</th>
          {showPatient && <th scope="col" className="font-normal px-3 py-2.5">Patient</th>}
          <th scope="col" className="font-normal px-3 py-2.5">{t.eye.right}</th>
          <th scope="col" className="font-normal px-3 py-2.5">{t.eye.left}</th>
          <th scope="col" className="font-normal px-3 py-2.5">Recommendation</th>
          <th scope="col" className="font-normal px-5 py-2.5 text-right">Status</th>
        </tr>
      </thead>
      <tbody>
        {items.map((s) => (
          <tr key={s.id} onClick={() => nav(`/app/screenings/${s.id}`)}
            className="border-b border-rule-2 last:border-0 hover:bg-accent-wash/30 cursor-pointer grid grid-cols-2 gap-2 px-5 py-3 md:table-row md:p-0">
            <td className="md:px-5 md:py-3 col-span-2 md:col-auto whitespace-nowrap">
              <Link to={`/app/screenings/${s.id}`} onClick={(e) => e.stopPropagation()} className="font-semibold hover:underline underline-offset-2">{fmtDate(s.created_at)}</Link>
            </td>
            {showPatient && <td className="md:px-3 md:py-3 text-ink-2 whitespace-nowrap">{s.patient_ref ?? 'Unlinked'}</td>}
            <td className="md:px-3 md:py-3">
              <span className="md:hidden text-micro text-ink-3 mr-1">R</span>{eyeCell(s, 'right')}
              {unknown(s).length > 0 && <span className="ml-1 inline-flex gap-1">{unknown(s).map((e) => <GradeChip key={e.image_id} grade={eyeGrade(e)} size="sm" />)}</span>}
            </td>
            <td className="md:px-3 md:py-3"><span className="md:hidden text-micro text-ink-3 mr-1">L</span>{eyeCell(s, 'left')}</td>
            <td className="md:px-3 md:py-3 text-ink-2">{s.referral ? humanize(s.referral.category) : '—'}</td>
            <td className="md:px-5 md:py-3 md:text-right"><ReviewTag s={s} /></td>
          </tr>
        ))}
      </tbody>
    </table>
    </div>
  )
}
