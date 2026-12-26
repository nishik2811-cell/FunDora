import { Link } from 'react-router-dom'
import { Logo } from '../components/AppShell'
import { FundusArt } from '../components/FundusArt'
import { useI18n } from '../i18n'

const steps = [
  ['Capture', 'Photograph each eye with a fundus camera. Mark which eye is which.'],
  ['Quality check', 'Blurred, dark or non-retinal photos are caught immediately, with advice on retaking them.'],
  ['Grade', 'A convolutional network scores the image across the diabetic retinopathy severity scale and for macular oedema.'],
  ['Explain', 'A heatmap shows which parts of the image drove the score. Uncertain results are labelled as uncertain.'],
  ['Review and follow up', 'Predefined rules decide what needs a clinician. The clinician confirms or corrects, and the report records both.'],
]

export default function Landing() {
  const { t, lang, setLang } = useI18n()
  return (
    <div className="min-h-screen">
      <header className="max-w-[1200px] mx-auto px-5 sm:px-8 h-16 flex items-center justify-between">
        <Logo />
        <nav className="flex items-center gap-2 sm:gap-4 text-small">
          <a href="#how" className="hidden sm:inline text-ink-2 hover:text-ink">How it works</a>
          <a href="#limits" className="hidden sm:inline text-ink-2 hover:text-ink">Limits</a>
          <button onClick={() => setLang(lang === 'en' ? 'hi' : 'en')} className="h-9 px-2 rounded-sm text-ink-2 hover:bg-sheet">{lang === 'en' ? 'हिंदी' : 'English'}</button>
          <Link to="/login" className="h-9 px-4 inline-flex items-center rounded-sm bg-ink text-white font-semibold">{t.signIn}</Link>
        </nav>
      </header>

      <section className="bg-pane text-pane-ink">
        <div className="max-w-[1200px] mx-auto px-5 sm:px-8 py-14 lg:py-20 grid lg:grid-cols-[1.1fr_1fr] gap-12 items-center">
          <div>
            <h1 className="text-display text-white max-w-[16ch]">Screen for diabetic retinopathy where the patient already is.</h1>
            <p className="mt-5 text-body max-w-[52ch]">
              FunDora helps health workers and eye clinics screen fundus photographs for diabetic retinopathy. It checks
              image quality, grades severity with a trained model, shows its reasoning, and sends the right cases to a clinician.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/login" className="h-11 px-5 inline-flex items-center rounded-sm bg-accent text-white font-semibold hover:bg-accent-ink">Start screening</Link>
              <a href="#how" className="h-11 px-5 inline-flex items-center rounded-sm border border-pane-ink/30 text-white hover:border-pane-ink">See the workflow</a>
            </div>
          </div>
          <div className="flex justify-center"><FundusArt className="w-full max-w-[440px]" /></div>
        </div>
      </section>

      <section className="max-w-[1200px] mx-auto px-5 sm:px-8 py-16 grid lg:grid-cols-[1fr_1.4fr] gap-12">
        <div>
          <h2 className="text-h1 max-w-[20ch]">Why screening matters</h2>
          <p className="mt-4 text-ink-2 max-w-[48ch]">
            Diabetic retinopathy damages the retina gradually and often causes no symptoms until vision is already affected.
            Regular retinal photographs find it early, but grading them takes trained specialists, and there are not enough of them.
          </p>
        </div>
        <div id="how">
          <h2 className="text-h1">How a screening runs</h2>
          <ol className="mt-6 border-t border-rule">
            {steps.map(([title, body], i) => (
              <li key={title} className="grid grid-cols-[2.5rem_1fr] gap-x-4 py-4 border-b border-rule">
                <span className="text-h2 text-accent tabular-nums">{i + 1}</span>
                <div>
                  <h3 className="font-semibold">{title}</h3>
                  <p className="text-small text-ink-2 mt-1 max-w-[60ch]">{body}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="bg-sheet border-y border-rule">
        <div className="max-w-[1200px] mx-auto px-5 sm:px-8 py-14 grid md:grid-cols-3 gap-10">
          <div>
            <h3 className="text-h2">For screening staff</h3>
            <p className="text-small text-ink-2 mt-2">Upload both eyes, get an immediate quality check, and a plain-language result with what to do next.</p>
          </div>
          <div>
            <h3 className="text-h2">For ophthalmologists</h3>
            <p className="text-small text-ink-2 mt-2">A review queue of flagged and uncertain cases, with the image, heatmap and model scores side by side.</p>
          </div>
          <div>
            <h3 className="text-h2">For programme leads</h3>
            <p className="text-small text-ink-2 mt-2">Counts of screenings, referrals and ungradable images, drawn only from recorded screenings.</p>
          </div>
        </div>
      </section>

      <section id="limits" className="max-w-[1200px] mx-auto px-5 sm:px-8 py-16">
        <h2 className="text-h1">What it is not</h2>
        <div className="mt-6 grid md:grid-cols-2 gap-x-12 gap-y-4 max-w-[980px] text-ink-2">
          <p>It is a research prototype and screening aid, not an approved diagnostic device. A clinician makes every final decision.</p>
          <p>The model was trained on 13,431 photographs: 204 from the hackathon’s public study, 3,662 from APTOS 2019 and 9,565 from OIA-DDR. It is evaluated on hackathon patients it never saw in training, and on separate public datasets. The figures, including where it is weak, are on the Model page.</p>
          <p>The heatmap shows where the model looked. It does not detect or confirm individual lesions.</p>
          <p>The assistant answers from recorded screenings and model outputs only. It cannot diagnose, prescribe, or change records.</p>
        </div>
      </section>

      <footer className="border-t border-rule">
        <div className="max-w-[1200px] mx-auto px-5 sm:px-8 py-6 flex flex-wrap justify-between gap-3 text-micro text-ink-3">
          <span>{t.appName} · {t.tagline}</span>
          <span>{t.notDiagnosis}</span>
        </div>
      </footer>
    </div>
  )
}
