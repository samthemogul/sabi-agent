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
