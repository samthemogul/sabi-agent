import { LANGUAGES, type LanguageCode } from '../lib/languages'

export function LanguagePicker({ value, onChange }: { value: LanguageCode; onChange: (c: LanguageCode) => void }) {
  return (
    <label className="relative">
      <span className="sr-only">Language</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value as LanguageCode)}
        className="appearance-none rounded-full border border-stone-200 bg-white/80 py-1.5 pl-2.5 pr-7 text-sm font-medium sm:pl-3 sm:pr-8 outline-none hover:border-stone-300 focus:border-brand-500 dark:border-white/10 dark:bg-ink-900/70 dark:hover:border-stone-700"
      >
        {LANGUAGES.map((l) => (
          <option key={l.code} value={l.code} title={l.code === "auto" ? "Follow whatever language I use" : undefined}>
            {l.code === 'auto' ? '🌍 Auto' : l.label}
            {l.voice ? '' : ' (text)'}
          </option>
        ))}
      </select>
      <svg viewBox="0 0 20 20" className="pointer-events-none absolute right-2.5 top-1/2 size-4 -translate-y-1/2 text-stone-400" fill="currentColor">
        <path d="M5.5 7.5l4.5 4.5 4.5-4.5" />
      </svg>
    </label>
  )
}
