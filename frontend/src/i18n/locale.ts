import { createContext, useContext } from 'react'
import type { Language, ThemePreference } from '../services/api/session'

type Locale = {
  lang: Language
  choose: (next: Language) => void
  dark: boolean
  themeMode: ThemePreference
  setThemeMode: (next: ThemePreference) => void
  toggle: () => void
  reducedMotion: boolean
  setReducedMotion: (next: boolean) => void
  t: (en: string, hi: string) => string
}
export const LocaleContext = createContext<Locale | null>(null)
export function useLocale() {
  const settings = useContext(LocaleContext)
  if (!settings) throw new Error('Missing language provider')
  return settings
}
