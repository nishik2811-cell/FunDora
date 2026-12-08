// The signature element: the model's output drawn on the ICDR severity scale. Instead of one confident label,
// each grade gets a column whose height is the model's score for it, and the referral boundary sits between
// mild and moderate, as in the grading scale itself. A spread-out distribution reads as uncertainty at a glance.
import type { Grade } from '../api/types'
import { useI18n } from '../i18n'
import { gradeColor } from './ui'

const ORDER: Grade[] = ['no_dr', 'mild', 'moderate', 'severe_pdr']

export function GradingRuler({ probs, grade, compact = false }: { probs: Record<Grade, number>; grade: Grade; compact?: boolean }) {
  const { t } = useI18n()
  const h = compact ? 44 : 84
  return (
    <figure className="m-0" aria-label="Model scores across severity grades">
      <div className="relative grid grid-cols-4 gap-1" style={{ height: h }}>
        {ORDER.map((g) => {
          const p = probs[g] ?? 0
          const chosen = g === grade
          return (
            <div key={g} className="relative flex flex-col justify-end">
              {!compact && (
                <span className={`text-micro text-center mb-1 ${chosen ? 'font-semibold text-ink' : 'text-ink-3'}`} style={{ fontVariantNumeric: 'tabular-nums' }}>
                  {Math.round(p * 100)}%
                </span>
              )}
              <div
                className={`rounded-t-[2px] transition-[height] duration-500 ${gradeColor[g].bar} ${chosen ? '' : 'opacity-35'}`}
                style={{ height: `${Math.max(p * (h - (compact ? 0 : 20)), 2)}px` }}
              />
            </div>
          )
        })}
        {/* Referral boundary between mild and moderate (ICDR referable DR = moderate NPDR or worse). */}
        <div className="absolute top-0 bottom-0 left-1/2 -translate-x-1/2 border-l border-dashed border-ink-2" aria-hidden />
        {!compact && <span className="absolute -top-0.5 left-1/2 ml-1.5 text-micro text-ink-2">refer</span>}
      </div>
      <div className="grid grid-cols-4 gap-1 border-t-2 border-ink mt-0">
        {ORDER.map((g) => (
          <div key={g} className={`pt-1.5 ${compact ? 'text-micro' : 'text-small'} ${g === grade ? 'font-semibold text-ink' : 'text-ink-2'} text-center leading-tight`}>
            {t.gradeShort[g]}
          </div>
        ))}
      </div>
      <figcaption className="sr-only">
        {ORDER.map((g) => `${t.gradeShort[g]} ${Math.round((probs[g] ?? 0) * 100)}%`).join(', ')}
      </figcaption>
    </figure>
  )
}
