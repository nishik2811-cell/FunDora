import { useModel } from '../api/queries'
import type { Grade } from '../api/types'
import { ErrorNote, PageHeader, pct, Sheet, SheetHeader, Spinner } from '../components/ui'
import { useI18n } from '../i18n'

type M = Record<string, unknown>
const num = (m: M | undefined, k: string) => (typeof m?.[k] === 'number' ? (m[k] as number) : null)

function Metric({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="bg-sheet px-4 py-3">
      <dt className="text-small text-ink-2">{label}</dt>
      <dd className="text-h2 mt-0.5 tabular-nums">{value}</dd>
      {note && <dd className="text-micro text-ink-3">{note}</dd>}
    </div>
  )
}

function Confusion({ labels, matrix }: { labels: string[]; matrix: number[][] }) {
  const max = Math.max(...matrix.flat(), 1)
  return (
    <table className="text-small border-collapse">
      <caption className="text-left text-micro text-ink-2 mb-2">Rows: reference grade · columns: model grade</caption>
      <thead><tr><th />{labels.map((l) => <th key={l} scope="col" className="font-normal text-ink-2 px-2 pb-1 text-center">{l}</th>)}</tr></thead>
      <tbody>
        {matrix.map((row, i) => (
          <tr key={i}>
            <th scope="row" className="font-normal text-ink-2 pr-3 text-right whitespace-nowrap">{labels[i]}</th>
            {row.map((v, j) => (
              <td key={j} className={`size-14 text-center tabular-nums border border-sheet ${i === j ? 'font-semibold' : ''}`}
                style={{ background: `rgba(11,122,104,${(v / max) * 0.75})`, color: v / max > 0.5 ? 'white' : undefined }}>{v}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default function Model() {
  const { t } = useI18n()
  const { data: m, isLoading, error, refetch } = useModel()
  if (isLoading) return <Spinner label="Loading model information" />
  if (error || !m) return <ErrorNote error={error} retry={() => refetch()} />
  const cv = m.metrics as Record<string, M> | undefined
  const tp = m.threshold_policy
  const validation = tp?.nested_validation
  // Sensitivity and specificity here are unrounded fractions over the pooled outer-fold images.
  const positivesCaught = validation && Math.round(validation.positives * validation.sensitivity)
  const falseFlags = validation && Math.round((validation.n - validation.positives) * (1 - validation.specificity))
  const nestedF1 = validation && positivesCaught != null && falseFlags != null
    ? (2 * positivesCaught) / (positivesCaught + validation.positives + falseFlags) : null
  const ref = cv?.referable, g4 = cv?.grade4, dme = cv?.dme, unq = cv?.ungradable
  return (
    <div className="max-w-[1100px]">
      <PageHeader title="About the model" sub="What the screening model does, how it was checked, and where it should not be trusted." />
      {!m.ready ? (
        <Sheet className="p-5"><p className="font-semibold">No model is loaded.</p><p className="text-small text-ink-2 mt-1">{m.reason}. Screenings are refused until a trained model artifact is installed.</p></Sheet>
      ) : (
        <div className="space-y-6">
          <Sheet>
            <SheetHeader title="What it does" />
            <div className="px-5 py-4 grid md:grid-cols-2 gap-6 text-small">
              <div className="space-y-2 text-ink-2 max-w-[60ch]">
                <p>A <span className="text-ink font-semibold">{m.backbone?.split('.')[0]}</span> convolutional network, pretrained on everyday photographs and fine-tuned on fundus images, reads a {m.input_size}×{m.input_size} crop of the retina.</p>
                <p>It outputs a score for each severity grade, a referable-DR score (moderate NPDR or worse), a macular oedema score, and an image-gradability score. A Grad-CAM heatmap shows which regions drove the score for the predicted grade.</p>
                <p>Before grading, each photo is checked for blur, darkness, glare and whether it is a retinal image at all. Ungradable photos get no grade.</p>
              </div>
              <dl className="space-y-2">
                {(m.supported_grades as Grade[]).map((g) => (
                  <div key={g} className="flex gap-3"><dt className="w-28 shrink-0 font-semibold">{t.gradeShort[g]}</dt><dd className="text-ink-2">{m.grade_definitions?.[g]}</dd></div>
                ))}
              </dl>
            </div>
          </Sheet>

          <Sheet>
            <SheetHeader title="How well it performed" sub="Patient-grouped 5-fold cross-validation on the training set: no patient appears in both training and test folds. Figures are from held-out folds only." />
            <div className="p-5 space-y-6">
              <div>
                <h3 className="text-small font-semibold mb-2">Referable diabetic retinopathy <span className="font-normal text-ink-3">· n = {num(ref, 'n') ?? '—'} graded images ({num(ref, 'pos') ?? '—'} referable)</span></h3>
                <dl className="grid grid-cols-2 md:grid-cols-5 gap-px bg-rule-2 border border-rule-2 rounded-md overflow-hidden">
                  {tp ? <>
                    <Metric label="Sensitivity" value={pct(tp.nested_validation.sensitivity, 1)} note={`95% CI ${pct(tp.nested_validation.sens_ci[0])}–${pct(tp.nested_validation.sens_ci[1])}`} />
                    <Metric label="Specificity" value={pct(tp.nested_validation.specificity, 1)} note={`95% CI ${pct(tp.nested_validation.spec_ci[0])}–${pct(tp.nested_validation.spec_ci[1])}`} />
                  </> : <>
                    <Metric label="Sensitivity" value={pct(num(ref, 'sensitivity'))} note="referable cases caught" />
                    <Metric label="Specificity" value={pct(num(ref, 'specificity'))} note="non-referable cleared" />
                  </>}
                  <Metric label="F1" value={(tp ? nestedF1 : num(ref, 'f1'))?.toFixed(3) ?? '—'} note={tp ? 'nested threshold evaluation' : undefined} />
                  <Metric label="ROC AUC" value={num(ref, 'auc')?.toFixed(2) ?? '—'} />
                  <Metric label="Calibration error" value={num(ref, 'ece')?.toFixed(3) ?? '—'} note="ECE, lower is better" />
                </dl>
                <p className="text-micro text-ink-3 mt-2">
                  {tp
                    ? <>The current model flags a referable-DR score at or above {tp.referable}. Threshold selection targeted {pct(tp.target_sensitivity)} sensitivity. Each validation fold used a threshold selected on separate patients. Across those folds, the classifier flagged {positivesCaught} of {validation?.positives} referable images and {falseFlags} other images. AUC and calibration error describe the underlying scores.</>
                    : `Each fold used a threshold chosen on separate patients, aiming for at least 90% sensitivity; the figures above are what it reached on held-out patients. The app uses ${m.thresholds?.referable}, the median of those thresholds.`}
                </p>
              </div>
              <div className="grid lg:grid-cols-[auto_1fr] gap-8 items-start">
                {Array.isArray(g4?.confusion) && <Confusion labels={(g4!.labels as Grade[]).map((g) => t.gradeShort[g])} matrix={g4!.confusion as number[][]} />}
                <div>
                  <h3 className="text-small font-semibold mb-2">Severity grade (4 classes) <span className="font-normal text-ink-3">· n = {(g4?.support as number[] | undefined)?.reduce((a, b) => a + b, 0) ?? '—'}</span></h3>
                  <dl className="grid grid-cols-2 gap-px bg-rule-2 border border-rule-2 rounded-md overflow-hidden">
                    <Metric label="Weighted F1" value={num(g4, 'weighted_f1')?.toFixed(2) ?? '—'} />
                    <Metric label="Macro F1" value={num(g4, 'macro_f1')?.toFixed(2) ?? '—'} />
                    <Metric label="Quadratic kappa" value={num(g4, 'qwk')?.toFixed(2) ?? '—'} />
                    <Metric label="Accuracy" value={pct(num(g4, 'accuracy'))} />
                  </dl>
                  {g4?.per_class_f1 != null && (
                    <p className="text-micro text-ink-2 mt-2">Per-class F1: {Object.entries(g4.per_class_f1 as Record<string, number>).map(([k, v]) => `${t.gradeShort[k as Grade]} ${v.toFixed(2)}`).join(' · ')}. Support: {(g4.support as number[]).join(' / ')} images.</p>
                  )}
                  <h3 className="text-small font-semibold mt-5 mb-2">Other outputs</h3>
                  <dl className="grid grid-cols-2 gap-px bg-rule-2 border border-rule-2 rounded-md overflow-hidden">
                    <Metric label="Macular oedema AUC" value={num(dme, 'auc')?.toFixed(2) ?? '—'} note={`n = ${num(dme, 'n') ?? '—'} (yes/no labels only)`} />
                    <Metric label="Ungradable detection AUC" value={num(unq, 'auc')?.toFixed(2) ?? '—'} note={`n = ${num(unq, 'n') ?? '—'} (all images)`} />
                  </dl>
                </div>
              </div>
              <p className="text-small text-ink-2 max-w-[75ch]">
                The brief reports a benchmark F1 of 0.88. The task definition, test split and averaging method for that number remain unverified.
                The internal results above use patient-grouped folds of the 204-image hackathon subset.
              </p>
            </div>
          </Sheet>

          <Sheet>
            <SheetHeader title="Limitations" />
            <ul className="px-5 py-4 space-y-2 text-small list-disc pl-10 max-w-[80ch]">{m.limitations?.map((l) => <li key={l}>{l}</li>)}</ul>
          </Sheet>

          <Sheet>
            <SheetHeader title="Technical details" />
            <dl className="px-5 py-4 grid sm:grid-cols-2 gap-x-8 gap-y-2 text-small">
              {[['Version', m.version], ['Preprocessing', m.preprocessing_version], ['Quality method', m.quality_method], ['Explanation', m.explanation_method],
                ['Training data', m.trained_on], ['Calibration', m.calibration_status],
                ['Referable threshold', pct(m.thresholds?.referable, 0)], ['Gradability threshold', pct(m.thresholds?.gradable, 0)]].map(([k, v]) => (
                <div key={k as string} className="flex gap-3 py-1 border-b border-rule-2"><dt className="w-40 shrink-0 text-ink-2">{k}</dt><dd className="break-words min-w-0">{v as string}</dd></div>
              ))}
            </dl>
          </Sheet>
          <p className="text-micro text-ink-3">Intended use: assisting trained staff with diabetic retinopathy screening in adults. {t.notDiagnosis}</p>
        </div>
      )}
    </div>
  )
}
