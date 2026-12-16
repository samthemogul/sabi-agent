export type LanguageCode = 'auto' | 'pcm' | 'en' | 'yo' | 'ha' | 'ig'

export interface LanguageOption {
  code: LanguageCode
  label: string // shown in the picker
  promptName: string // what the agent is told
  voice: boolean // ElevenLabs can speak it (TTS)
}

export const LANGUAGES: LanguageOption[] = [
  { code: 'auto', label: 'Auto', promptName: 'auto', voice: true },
  { code: 'pcm', label: 'Pidgin', promptName: 'Nigerian Pidgin', voice: true },
  { code: 'en', label: 'English', promptName: 'English', voice: true },
  { code: 'yo', label: 'Yorùbá', promptName: 'Yoruba', voice: true },
  { code: 'ha', label: 'Hausa', promptName: 'Hausa', voice: true },
  // ElevenLabs TTS doesn't list Igbo yet: Sabi understands and writes it, but speech will be accented.
  { code: 'ig', label: 'Igbo', promptName: 'Igbo', voice: false },
]

export const languageByCode = (code: LanguageCode) => LANGUAGES.find((l) => l.code === code) ?? LANGUAGES[0]

export interface Suggestion {
  icon: string
  lang: string
  text: string
}

export const SUGGESTIONS: Suggestion[] = [
  { icon: '🍛', lang: 'Pidgin', text: 'Abeg, order two jollof rice and one chicken, deliver to Bariga by 7pm.' },
  { icon: '⏰', lang: 'Pidgin', text: 'Remind me say I get supervisor meeting Wednesday 3pm.' },
  { icon: '💼', lang: 'English', text: 'Track my ElevenLabs application, I just applied today.' },
  { icon: '📅', lang: 'Yorùbá', text: 'Ẹ jọ̀ọ́, rán mi létí pé mo ní ìpàdé ní ọjọ́rú agogo mẹ́ta.' },
  { icon: '🛍️', lang: 'Hausa', text: 'Don Allah, ina so in yi odar shinkafa biyu da kaza ɗaya.' },
  { icon: '👋', lang: 'Igbo', text: 'Ndewo! Gịnị ka ị nwere ike ime?' },
]

type DayPart = 'morning' | 'afternoon' | 'evening'
const dayPart = (h = new Date().getHours()): DayPart => (h < 12 ? 'morning' : h < 17 ? 'afternoon' : 'evening')
const pick = <T,>(xs: T[]) => xs[Math.floor(Math.random() * xs.length)]

const GREETINGS: Record<Exclude<LanguageCode, 'auto'>, Record<DayPart, string[]> & { resume: string[] }> = {
  pcm: {
    morning: ['Good morning o!', 'Morning! How body?', 'How far, how your morning dey go?'],
    afternoon: ['How far!', 'Good afternoon o!', 'How the day dey go?'],
    evening: ['Good evening o!', 'How far, how day go?', 'Evening! I dey hear you.'],
    resume: ['I dey hear you.', 'Oya, I dey here.', 'Yes o, talk am.'],
  },
  en: {
    morning: ['Good morning!', 'Morning! How are you doing?'],
    afternoon: ['Good afternoon!', 'Hey, how’s your day going?'],
    evening: ['Good evening!', 'Hey, how was your day?'],
    resume: ['I’m listening.', 'Go ahead, I’m here.'],
  },
  yo: {
    morning: ['Ẹ kú àárọ̀ o!', 'Ẹ kàárọ̀! Ṣé dáadáa ni?'],
    afternoon: ['Ẹ kú ọ̀sán o!', 'Ẹ káàsán!'],
    evening: ['Ẹ kú ìrọ̀lẹ́ o!', 'Ẹ kú alẹ́!'],
    resume: ['Mo ń gbọ́ ọ.', 'Mo wà níbí, ẹ sọ.'],
  },
  ha: {
    morning: ['Ina kwana!', 'Barka da safiya!'],
    afternoon: ['Barka da rana!', 'Sannu!'],
    evening: ['Barka da yamma!', 'Sannu da yamma!'],
    resume: ['Ina jin ka.', 'Ina nan, faɗa.'],
  },
  ig: {
    morning: ['Ụtụtụ ọma!', 'Ndewo!'],
    afternoon: ['Ndewo!', 'Kedu?'],
    evening: ['Mgbede ọma!', 'Ndewo!'],
    resume: ['Ana m ege gị ntị.', 'Gaa n’ihu, a nọ m ebe a.'],
  },
}

/** A short, varied voice opener in the chosen language (Pidgin for "auto"). Never a capability list. */
export function voiceGreeting(code: LanguageCode, resuming: boolean): string {
  const g = GREETINGS[code === 'auto' ? 'pcm' : code]
  return pick(resuming ? g.resume : g[dayPart()])
}
