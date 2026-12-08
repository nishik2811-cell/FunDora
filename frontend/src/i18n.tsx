// English + Hindi UI copy. Hindi clinical wording is a draft that has NOT been reviewed by a native-speaking
// clinician; `t.clinicalNote` is shown beside clinical text when Hindi is active.
import { createContext, useContext, useState, type ReactNode } from 'react'

export type Lang = 'en' | 'hi'

const en = {
  appName: 'FunDora',
  tagline: 'Retinal screening for diabetic retinopathy',
  nav: { dashboard: 'Overview', screen: 'New screening', batch: 'Batch', review: 'Review queue', history: 'Patients', analytics: 'Analytics', model: 'Model', settings: 'Settings' },
  signIn: 'Sign in', signOut: 'Sign out', username: 'Username', password: 'Password',
  grade: {
    no_dr: 'No diabetic retinopathy detected',
    mild: 'Mild non-proliferative DR',
    moderate: 'Moderate non-proliferative DR',
    severe_pdr: 'Severe non-proliferative or proliferative DR',
  },
  gradeShort: { no_dr: 'None', mild: 'Mild', moderate: 'Moderate', severe_pdr: 'Severe / PDR' },
  gradeExplain: {
    no_dr: 'The model found no signs of diabetic retinopathy in this photograph.',
    mild: 'Small changes such as microaneurysms may be present. Usually monitored with regular screening.',
    moderate: 'More widespread changes such as haemorrhages or exudates may be present. Needs an eye specialist’s assessment.',
    severe_pdr: 'Changes associated with sight-threatening disease may be present. Needs prompt specialist assessment.',
  },
  ungradable: 'Image could not be assessed',
  ungradableShort: 'Ungradable',
  issues: {
    blur: 'The photo is out of focus or hazy.',
    too_dark: 'The photo is too dark to see the retina clearly.',
    overexposed: 'Parts of the photo are washed out by glare.',
    low_retina_coverage: 'Too little of the retina is visible in the frame.',
    not_fundus: 'This does not look like a retinal (fundus) photograph.',
    low_quality: 'The quality model judged this photo too poor for a reliable grade.',
  },
  recapture: 'Retake the photo: dilate if possible, clean the lens, centre the optic disc, and keep the eye steady.',
  uncertainty: { low: 'Clear result', moderate: 'Some uncertainty', high: 'Uncertain result' },
  eye: { left: 'Left eye', right: 'Right eye', unknown: 'Eye not specified' },
  aiResult: 'AI screening result',
  notDiagnosis: 'Screening aid only. Not a diagnosis. A clinician makes the final decision.',
  clinicalNote: '',
}

type Dict = typeof en

const hi: Dict = {
  appName: 'FunDora',
  tagline: 'डायबिटिक रेटिनोपैथी के लिए रेटिना जाँच',
  nav: { dashboard: 'सारांश', screen: 'नई जाँच', batch: 'बैच', review: 'समीक्षा सूची', history: 'मरीज़', analytics: 'विश्लेषण', model: 'मॉडल', settings: 'सेटिंग्स' },
  signIn: 'साइन इन करें', signOut: 'साइन आउट', username: 'उपयोगकर्ता नाम', password: 'पासवर्ड',
  grade: {
    no_dr: 'डायबिटिक रेटिनोपैथी के लक्षण नहीं मिले',
    mild: 'हल्की नॉन-प्रोलिफ़रेटिव DR',
    moderate: 'मध्यम नॉन-प्रोलिफ़रेटिव DR',
    severe_pdr: 'गंभीर नॉन-प्रोलिफ़रेटिव या प्रोलिफ़रेटिव DR',
  },
  gradeShort: { no_dr: 'कोई नहीं', mild: 'हल्की', moderate: 'मध्यम', severe_pdr: 'गंभीर / PDR' },
  gradeExplain: {
    no_dr: 'मॉडल को इस तस्वीर में डायबिटिक रेटिनोपैथी के लक्षण नहीं मिले।',
    mild: 'छोटे बदलाव (जैसे माइक्रोएन्यूरिज़्म) हो सकते हैं। आमतौर पर नियमित जाँच से निगरानी की जाती है।',
    moderate: 'अधिक बदलाव (जैसे रक्तस्राव या एक्सुडेट) हो सकते हैं। नेत्र विशेषज्ञ से जाँच ज़रूरी है।',
    severe_pdr: 'दृष्टि के लिए ख़तरनाक बदलाव हो सकते हैं। जल्द नेत्र विशेषज्ञ से जाँच ज़रूरी है।',
  },
  ungradable: 'तस्वीर का आकलन नहीं हो सका',
  ungradableShort: 'आकलन संभव नहीं',
  issues: {
    blur: 'तस्वीर धुंधली है।',
    too_dark: 'तस्वीर बहुत अँधेरी है।',
    overexposed: 'चमक के कारण तस्वीर के हिस्से साफ़ नहीं हैं।',
    low_retina_coverage: 'फ़्रेम में रेटिना का बहुत कम हिस्सा दिख रहा है।',
    not_fundus: 'यह रेटिना (फ़ंडस) की तस्वीर नहीं लगती।',
    low_quality: 'गुणवत्ता मॉडल के अनुसार यह तस्वीर भरोसेमंद ग्रेड के लिए पर्याप्त अच्छी नहीं है।',
  },
  recapture: 'तस्वीर दोबारा लें: हो सके तो पुतली फैलाएँ, लेंस साफ़ करें, ऑप्टिक डिस्क को बीच में रखें और आँख स्थिर रखें।',
  uncertainty: { low: 'स्पष्ट परिणाम', moderate: 'कुछ अनिश्चितता', high: 'अनिश्चित परिणाम' },
  eye: { left: 'बाईं आँख', right: 'दाईं आँख', unknown: 'आँख नहीं बताई गई' },
  aiResult: 'AI जाँच परिणाम',
  notDiagnosis: 'केवल जाँच में सहायता। यह निदान नहीं है। अंतिम निर्णय चिकित्सक का होगा।',
  clinicalNote: 'हिंदी चिकित्सा अनुवाद की चिकित्सक द्वारा समीक्षा अभी बाकी है।',
}

const dicts = { en, hi }
const Ctx = createContext<{ lang: Lang; t: Dict; setLang: (l: Lang) => void }>({ lang: 'en', t: en, setLang: () => {} })

function initial(): Lang {
  try {
    return localStorage.getItem('lang') === 'hi' ? 'hi' : 'en'
  } catch {
    return 'en'
  }
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initial)
  const setLang = (l: Lang) => {
    setLangState(l)
    document.documentElement.lang = l
    try { localStorage.setItem('lang', l) } catch { /* private mode */ }
  }
  return <Ctx.Provider value={{ lang, t: dicts[lang], setLang }}>{children}</Ctx.Provider>
}

export const useI18n = () => useContext(Ctx)
